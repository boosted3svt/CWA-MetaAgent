"""Compare Calibre metadata with bounded ebook evidence. JSON goes to stdout."""

import argparse
import hashlib
import json
import re
import sqlite3
from collections import Counter
from contextlib import closing
from pathlib import Path

from .__main__ import normalize, review
from .isbn import canonical


def inventory(root, ids, limit, title_contains=None):
    uri = (root / "metadata.db").as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA query_only = ON")
        db.execute("BEGIN")
        filters = []
        parameters = list(ids)
        if ids:
            filters.append("b.id IN (" + ",".join("?" for _ in ids) + ")")
        if title_contains:
            filters.append("instr(lower(b.title), lower(?)) > 0")
            parameters.append(title_contains)
        where = "WHERE " + " AND ".join(filters) if filters else ""
        records = db.execute(f"""
            SELECT b.id, b.title, b.path, s.name AS series, b.series_index
            FROM books b
            LEFT JOIN books_series_link l ON l.book = b.id
            LEFT JOIN series s ON s.id = l.series
            {where} ORDER BY b.id LIMIT ?
        """, (*parameters, limit)).fetchall()
        for row in records:
            book = dict(row)
            key = (book["id"],)
            book["authors"] = [
                item[0] for item in db.execute("""
                    SELECT a.name FROM books_authors_link l JOIN authors a ON a.id = l.author
                    WHERE l.book = ? ORDER BY l.id
                """, key)
            ]
            book["identifiers"] = dict(db.execute(
                "SELECT type, val FROM identifiers WHERE book = ?", key
            ))
            book["formats"] = [dict(item) for item in db.execute("""
                SELECT format, name FROM data WHERE book = ?
                ORDER BY CASE UPPER(format) WHEN 'EPUB' THEN 0 WHEN 'MOBI' THEN 1 ELSE 2 END
            """, key)]
            if not book["series"]:
                book["series_index"] = None
            yield book


def confined(root, path):
    resolved = (root / path).resolve()
    if not resolved.is_relative_to(root):
        raise ValueError("record path escapes the library")
    return resolved


def compare(stored, observed, trustworthy_source=True):
    observed = sorted(set(value for value in observed if value))
    distinct = {normalize(value) for value in observed}
    expected = {normalize(value) for value in stored if value}
    if not distinct:
        status = "unknown"
    elif not expected:
        status = "database_missing"
    elif distinct == expected:
        status = "agrees"
    elif distinct & expected:
        status = "mixed_evidence"
    else:
        status = "differs"
    return {"status": status, "observed": observed, "direct_from_source": trustworthy_source}


def audit_book(root, book):
    result = {"database": book}
    try:
        cover = confined(root, Path(book["path"]) / "cover.jpg")
        library_cover = None
        if cover.is_file():
            with cover.open("rb") as stream:
                library_cover = hashlib.file_digest(stream, "sha256").hexdigest()
        result["library_cover_sha256"] = library_cover
        chosen = next((item for item in book["formats"] if item["format"].upper() in {"EPUB", "MOBI"}), None)
        if chosen is None:
            return {**result, "disposition": "skipped", "reason": "no supported ebook format"}
        relative = Path(book["path"]) / (chosen["name"] + "." + chosen["format"].lower())
        scan = review(confined(root, relative), [])
        if scan["disposition"] == "failed":
            return {**result, "format": chosen["format"], "disposition": "failed", "reason": scan["reason"]}
    except (OSError, ValueError) as error:
        return {**result, "disposition": "failed", "reason": str(error)}

    evidence = scan["evidence"]
    direct = chosen["format"].upper() == "EPUB"
    observed_titles = [
        item["heading"] for item in evidence["headings"]
        if not re.match(r"^(chapter|part|section)\b", item["heading"], re.IGNORECASE)
    ]
    title_members = {
        item["member"] for item in evidence["headings"]
        if normalize(item["heading"]) == normalize(book["title"])
    }
    embedded = evidence.get("converted_metadata") or {
        "title": evidence.get("embedded_title"), "authors": evidence.get("embedded_authors", [])
    }
    cover_evidence = evidence.get("cover") or {}
    ebook_cover = cover_evidence.get("sha256")
    cover_status = "unknown"
    if ebook_cover and library_cover:
        cover_status = "same_bytes" if ebook_cover == library_cover else "different_bytes"
    elif ebook_cover:
        cover_status = "library_cover_missing"
    identifiers = book["identifiers"]
    result.update({
        "file": str(relative),
        "format": chosen["format"],
        "disposition": "review",
        "evidence": evidence,
        "comparisons": {
            "title_headings": compare([book["title"]], observed_titles, direct),
            "title_page_candidates": compare(
                [book["title"]], [item["title"] for item in evidence["title_pages"]], direct,
            ),
            "author_bylines": compare(
                book["authors"],
                [item["author"] for item in evidence["bylines"] if item["member"] in title_members],
                direct,
            ),
            "isbn_front_matter": compare(
                [canonical(identifiers.get("isbn", ""))],
                [item["isbn13"] for item in evidence["isbn_candidates"]],
                direct,
            ),
            "embedded_title": compare([book["title"]], [embedded.get("title")], direct),
            "embedded_authors": compare(book["authors"], embedded.get("authors", []), direct),
            "cover": {"status": cover_status, "direct_from_source": direct},
        },
    })
    return result


def markdown(report):
    def cell(value):
        if value is None:
            return "—"
        return str(value).replace("|", "&#124;").replace("\n", " ").replace("\r", " ")

    lines = [
        "# Calibre library dry-run",
        "",
        f"Records examined: {report['records_examined']}.",
        "",
        "Disagreements are review clues. Cover comparison uses file bytes only.",
    ]
    reviewed = report["dispositions"].get("review", 0)
    if reviewed:
        for key, label in (("title_headings", "heading evidence"), ("title_page_candidates", "title and author pairs")):
            available = reviewed - report["comparison_counts"][key].get("unknown", 0)
            lines.append(f"Books with {label}: {available}/{reviewed} scanned.")
    for record in report["records"]:
        book = record["database"]
        lines.extend(["", f"## Book {book['id']} — {cell(book['title'])}", ""])
        if record["disposition"] != "review":
            lines.append(f"{record['disposition'].capitalize()} — {cell(record['reason'])}")
            continue
        lines.extend([
            f"File: {cell(record['file'])}",
            "",
            "| Field | Database | Ebook evidence | Result |",
            "| --- | --- | --- | --- |",
        ])
        stored = {
            "title_headings": book["title"],
            "title_page_candidates": book["title"],
            "embedded_title": book["title"],
            "author_bylines": ", ".join(book["authors"]),
            "embedded_authors": ", ".join(book["authors"]),
            "isbn_front_matter": book["identifiers"].get("isbn"),
            "cover": record["library_cover_sha256"],
        }
        for field, item in record["comparisons"].items():
            observed = ", ".join(item.get("observed", [])) or None
            if field == "cover":
                observed = (record["evidence"].get("cover") or {}).get("sha256")
            provenance = "" if item["direct_from_source"] else " (converted MOBI)"
            lines.append(
                f"| {field.replace('_', ' ')} | {cell(stored[field])} | "
                f"{cell(observed)}{provenance} | {item['status'].replace('_', ' ')} |"
            )
        evidence = record["evidence"]
        lines.extend(["", f"Sampled {evidence['xhtml_members_examined']} HTML documents including "
                      f"{len(evidence['image_only_members'])} with images and no visible text."])
        for pair in evidence["title_pages"]:
            lines.append(f"- {cell(pair['title'])} / {cell(pair['author'])} "
                         f"({cell(pair['basis'])}, {cell(pair['member'])})")
        unpaired = sorted({
            item["author"] for item in record["evidence"]["bylines"]
        } - set(record["comparisons"]["author_bylines"]["observed"]))
        if unpaired:
            lines.extend(["", "Uncorroborated author mentions: " + cell(", ".join(unpaired))])
    return "\n".join(lines)

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--library", type=Path, required=True)
    parser.add_argument("--id", type=int, action="append", default=[])
    parser.add_argument("--title-contains", help="filter stored titles by a substring")
    parser.add_argument("--limit", type=int, default=10)
    parser.add_argument("--format", choices=("json", "markdown"), default="json")
    args = parser.parse_args()
    if not 1 <= args.limit <= 100 or any(book_id < 1 for book_id in args.id) or len(args.id) > args.limit:
        parser.error("use a limit of 1–100 and positive book IDs within that limit")
    root = args.library.resolve()
    try:
        books = list(inventory(root, args.id, args.limit, args.title_contains))
    except sqlite3.Error as error:
        parser.error(f"cannot read the library database: {error}")
    records = [audit_book(root, book) for book in books]
    statuses = Counter(item["disposition"] for item in records)
    comparisons = {}
    for record in records:
        for field, item in record.get("comparisons", {}).items():
            comparisons.setdefault(field, Counter())[item["status"]] += 1
    report = {
        "mode": "read_only", "records_examined": len(records), "dispositions": statuses,
        "comparison_counts": comparisons,
        "missing_requested_ids": sorted(set(args.id) - {book["id"] for book in books}),
        "records": records,
    }
    print(markdown(report) if args.format == "markdown" else json.dumps(report, ensure_ascii=False, indent=2))
    return int(not records or bool(statuses["failed"]))


if __name__ == "__main__":
    raise SystemExit(main())
