"""Generate synthetic books and run the evaluator without touching a library."""

import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from xml.sax.saxutils import escape
from zipfile import ZipFile

from metaagent.__main__ import review
from metaagent.evaluate import score


def identity(title, author="Diana Gabaldon"):
    return {"title": title, "author": author}


def make_epub(path, baseline, headings, byline):
    with ZipFile(path, "w") as archive:
        archive.writestr("mimetype", "application/epub+zip")
        archive.writestr(
            "META-INF/container.xml",
            '<container><rootfiles><rootfile full-path="book.opf"/></rootfiles></container>',
        )
        archive.writestr(
            "book.opf",
            f'<package><metadata><title>{escape(baseline["title"])}</title>'
            f'<creator>{escape(baseline["author"])}</creator></metadata>'
            '<manifest><item id="front" href="front.xhtml" media-type="application/xhtml+xml"/>'
            '</manifest><spine><itemref idref="front"/></spine></package>',
        )
        content = "".join(f"<h1>{escape(text)}</h1>" for text in headings)
        content += f"<p>By {escape(byline)}</p>" if byline else ""
        archive.writestr("front.xhtml", f"<html><body>{content}</body></html>")


def run():
    fiery = identity("The Fiery Cross")
    drums = identity("Drums of Autumn")
    collection = identity("Outlander Collection")
    other = identity("Example Standalone", "Example Author")
    catalog = [
        {**work, "source": "synthetic catalog"}
        for work in (fiery, drums, other)
    ]
    fixtures = [
        ("mislabeled-fiery", fiery, collection, [fiery["title"]], fiery["author"]),
        ("mislabeled-drums", drums, collection, [drums["title"]], drums["author"]),
        ("omnibus", collection, collection, [fiery["title"], drums["title"]], collection["author"]),
        ("already-correct", other, other, [other["title"]], other["author"]),
        ("misleading-excerpt", other, other, [fiery["title"]], other["author"]),
        ("no-byline", drums, collection, [drums["title"]], None),
        ("no-title-heading", other, other, ["Chapter One"], other["author"]),
        ("corrupted", fiery, None, None, None),
        ("unknown-truth", None, collection, [fiery["title"]], fiery["author"]),
    ]
    report = []
    labels = {}
    with TemporaryDirectory() as root:
        for name, work, baseline, headings, byline in fixtures:
            folder = Path(root, name)
            folder.mkdir()
            ebook = folder / "fixture.epub"
            if headings is None:
                ebook.write_bytes(b"invalid EPUB")
            else:
                make_epub(ebook, baseline, headings, byline)
            before = hashlib.sha256(ebook.read_bytes()).hexdigest()
            result = review(ebook, catalog)
            assert hashlib.sha256(ebook.read_bytes()).hexdigest() == before
            result["path"] = name
            report.append(result)
            labels[name] = {"work": work, "baseline": baseline}
    return {"dataset": "synthetic development fixtures", **score(report, labels)}


if __name__ == "__main__":
    print(json.dumps(run(), indent=2))
