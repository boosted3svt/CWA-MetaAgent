import hashlib
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from zipfile import ZipFile

from metaagent.__main__ import review


CATALOG = [
    {"title": "The Fiery Cross", "author": "Diana Gabaldon", "source": "synthetic test catalog"},
    {"title": "Drums of Autumn", "author": "Diana Gabaldon", "source": "synthetic test catalog"},
]


def write_fixture(path, chapters, byline="Diana Gabaldon", body=None):
    with ZipFile(path, "w") as archive:
        archive.writestr("mimetype", "application/epub+zip")
        archive.writestr(
            "META-INF/container.xml",
            '<container><rootfiles><rootfile full-path="OPS/book.opf"/></rootfiles></container>',
        )
        archive.writestr(
            "OPS/book.opf",
            '<package><metadata><title>Outlander Collection</title></metadata>'
            '<manifest><item id="front" href="front.xhtml" media-type="application/xhtml+xml"/>'
            '</manifest><spine><itemref idref="front"/></spine></package>',
        )
        headings = "".join(f"<h1>{title}</h1>" for title in chapters)
        if body is None:
            body = f"{headings}<p>By {byline}</p>"
        archive.writestr("OPS/front.xhtml", f"<html><body>{body}</body></html>")


class ReviewTests(TestCase):
    def test_same_filename_distinct_candidates_and_collection_review(self):
        with TemporaryDirectory() as directory:
            for index, chapters in enumerate([
                ("The Fiery Cross",), ("Drums of Autumn",),
                ("The Fiery Cross", "Drums of Autumn"),
            ]):
                with self.subTest(chapters=chapters):
                    folder = Path(directory) / str(index)
                    folder.mkdir()
                    path = folder / "Outlander Collection.epub"
                    write_fixture(path, chapters)
                    before = path.read_bytes()
                    result = review(path, CATALOG)
                    self.assertEqual(result["disposition"], "review", result)
                    self.assertEqual([x["title"] for x in result["catalog_matches"]], list(chapters))
                    if len(chapters) == 1:
                        self.assertEqual(result["candidate_diff"]["title"]["candidate"], chapters[0])
                    else:
                        self.assertEqual(result["candidate_diff"], {})
                    self.assertEqual(path.read_bytes(), before)
                    self.assertEqual(review(path, CATALOG), result)

    def test_corrupted_file(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "broken.epub"
            path.write_bytes(b"bad archive")
            self.assertEqual(review(path, CATALOG)["disposition"], "failed")

    def test_mismatched_byline_is_not_corroboration(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "book.epub"
            write_fixture(path, ["The Fiery Cross"], byline="Another Author")
            result = review(path, CATALOG)
            self.assertEqual(result["author_corroboration"], [])
            self.assertEqual(result["disposition"], "review")

    def test_mobi_conversion_runs_on_disposable_copy(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "book.mobi"
            original = b"synthetic MOBI input for adapter test"
            path.write_bytes(original)

            def convert(command, **kwargs):
                staged, output = map(Path, command[1:])
                self.assertNotEqual(staged, path)
                self.assertEqual(staged.read_bytes(), original)
                self.assertEqual(kwargs["cwd"], staged.parent)
                self.assertEqual(kwargs["timeout"], 60)
                write_fixture(output, ["The Fiery Cross"])

            with patch("metaagent.mobi.shutil.which", return_value="/bin/ebook-convert"):
                with patch("metaagent.mobi.subprocess.run", side_effect=convert):
                    result = review(path, CATALOG)
            self.assertEqual(result["disposition"], "review")
            self.assertEqual(result["evidence"]["sha256"], hashlib.sha256(original).hexdigest())
            self.assertEqual(result["evidence"]["extraction"], "calibre_mobi_to_epub")
            self.assertEqual(result["candidate_diff"], {})
            self.assertEqual(result["author_corroboration"][0]["author"], "Diana Gabaldon")
            self.assertEqual(path.read_bytes(), original)

    def test_mobi_converter_timeout_and_missing_binary(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "book.mobi"
            path.write_bytes(b"fixture")
            with patch("metaagent.mobi.shutil.which", return_value=None):
                self.assertIn("requires Calibre", review(path, CATALOG)["reason"])
            timeout = subprocess.TimeoutExpired("ebook-convert", 60)
            with patch("metaagent.mobi.shutil.which", return_value="/bin/ebook-convert"):
                with patch("metaagent.mobi.subprocess.run", side_effect=timeout):
                    result = review(path, CATALOG)
            self.assertEqual(result["disposition"], "failed")
            self.assertIn("exceeded 60 seconds", result["reason"])

    def test_prose_starting_with_by_is_not_a_byline(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "book.epub"
            write_fixture(path, ["Purgatory"], byline="the dark side, she thought. Anything but that.")
            result = review(path, [])
            self.assertEqual(result["evidence"]["bylines"], [])

    def test_plain_title_pair_with_conflicting_package_title(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "collection.epub"
            write_fixture(path, [], body="<p>The <b>Fiery</b> Cross<br/>By Diana Gabaldon</p>")
            record = review(path, CATALOG)
            self.assertEqual(record["evidence"]["headings"], [])
            self.assertEqual(record["evidence"]["title_pages"], [{
                "title": "The Fiery Cross", "author": "Diana Gabaldon",
                "member": "OPS/front.xhtml", "basis": "adjacent byline",
            }])
            self.assertEqual(record["candidate_diff"]["title"]["original"], "Outlander Collection")
            self.assertEqual(len(record["author_corroboration"]), 1)

    def test_multiple_title_pairs_remain_ambiguous(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "book.epub"
            write_fixture(path, [], body="<div>The Fiery Cross</div><div>By Diana Gabaldon</div>"
                                         "<p>Drums of Autumn</p><p>By Diana Gabaldon</p>")
            record = review(path, CATALOG)
            self.assertEqual(len(record["evidence"]["title_pages"]), 2)
            self.assertEqual(record["candidate_diff"], {})
            self.assertEqual(record["disposition"], "review")

    def test_scan_distinguishes_image_only_and_ignores_sample_or_prose(self):
        cases = [
            ('<img src="front.jpg" alt="Drums of Autumn"/>', True),
            ("<p>Sample chapter</p><p>The Fiery Cross</p><p>By Diana Gabaldon</p>", False),
            ("<p>A noise in the distance.</p><p>By the time she arrived, it was over.</p>", False),
            ("<nav><p>The Fiery Cross</p><p>By Diana Gabaldon</p></nav>", False),
        ]
        with TemporaryDirectory() as directory:
            for body, image_only in cases:
                with self.subTest(body=body):
                    path = Path(directory) / "book.epub"
                    write_fixture(path, [], body=body)
                    evidence = review(path, CATALOG)["evidence"]
                    self.assertEqual(evidence["title_pages"], [])
                    self.assertEqual(bool(evidence["image_only_members"]), image_only)

    def test_marked_title_page_recovers_plain_author(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "fixture.epub"
            write_fixture(path, [], body='<section epub:type="titlepage">'
                          '<div>Drums of Autumn</div><div>Diana Gabaldon</div></section>')
            pair, = review(path, CATALOG)["evidence"]["title_pages"]
            self.assertEqual(pair["basis"], "marked title page")
            self.assertEqual((pair["title"], pair["author"]), ("Drums of Autumn", "Diana Gabaldon"))
