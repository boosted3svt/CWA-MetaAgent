"""Review-only identification against an offline candidate list."""

import argparse
import json
import unicodedata
from pathlib import Path
from xml.etree.ElementTree import ParseError
from zipfile import BadZipFile

from . import epub, mobi


def normalize(value):
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())


def review(path, candidates):
    try:
        collectors = {".epub": epub.collect, ".mobi": mobi.collect}
        collect = collectors.get(path.suffix.lower())
        if collect is None:
            raise ValueError("this prototype reads EPUB and MOBI")
        evidence = collect(path)
    except (OSError, ValueError, KeyError, ParseError, BadZipFile, NotImplementedError, RuntimeError) as error:
        return {"path": str(path), "disposition": "failed", "reason": str(error)}

    headings = {normalize(item["heading"]) for item in evidence["headings"]}
    titles = headings | {normalize(item["title"]) for item in evidence["title_pages"]}
    matches = [item for item in candidates if normalize(item["title"]) in titles]
    original = evidence.get("embedded_title")
    byline_matches = []
    for candidate in matches:
        author = candidate.get("author")
        if not author:
            continue
        title_members = {
            item["member"] for item in evidence["headings"]
            if normalize(item["heading"]) == normalize(candidate["title"])
        }
        for byline in evidence["bylines"]:
            if byline["member"] in title_members and normalize(byline["author"]) == normalize(author):
                byline_matches.append({"title": candidate["title"], **byline})
        for pair in evidence["title_pages"]:
            if (normalize(pair["title"]) == normalize(candidate["title"])
                    and normalize(pair["author"]) == normalize(author)):
                witness = {"title": candidate["title"], "member": pair["member"], "author": pair["author"]}
                if witness not in byline_matches:
                    byline_matches.append(witness)
    diff = {}
    if len(matches) == 1:
        title = matches[0]["title"]
        if original and normalize(original) != normalize(title):
            diff["title"] = {"original": original, "candidate": title}
        reason = "One catalog title matches opening-page evidence. Verify work and collection status."
    elif matches:
        reason = "Multiple catalog titles match opening-page evidence. Check for collection or excerpts."
    else:
        reason = "No catalog title matches the sampled opening pages."
    return {
        "path": str(path),
        "disposition": "review",
        "evidence": evidence,
        "catalog_matches": matches,
        "author_corroboration": byline_matches,
        "candidate_diff": diff,
        "reason": reason,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--catalog", required=True, type=Path)
    parser.add_argument("ebooks", nargs="+", type=Path)
    args = parser.parse_args()
    try:
        candidates = json.loads(args.catalog.read_text(encoding="utf-8"))
        if not isinstance(candidates, list) or any(
            not isinstance(item, dict)
            or any(not isinstance(item.get(key), str) or not item[key].strip()
                   for key in ("title", "source"))
            or ("author" in item and (not isinstance(item["author"], str) or not item["author"].strip()))
            for item in candidates
        ):
            raise ValueError("expected candidate title and source strings, with an optional author string")
    except (OSError, ValueError) as error:
        parser.error(f"invalid catalog: {error}")
    records = [review(path, candidates) for path in args.ebooks]
    print(json.dumps(records, ensure_ascii=False, indent=2))
    return int(any(item["disposition"] == "failed" for item in records))


if __name__ == "__main__":
    raise SystemExit(main())
