import json
import sqlite3
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from zipfile import ZipFile

from test_review import write_fixture
from metaagent.isbn import extract


class AuditTests(TestCase):
    def test_isbn_checksum_and_normalization(self):
        self.assertEqual(
            extract("ISBN-10: 0-306-40615-2; ISBN: 978-0-306-40615-7; ISBN 9780306406158"),
            ["9780306406157"],
        )

    def test_library_cli_reports_mismatch_without_changes(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            folder = root / "Fixture (123)"
            folder.mkdir()
            book = folder / "fixture.epub"
            write_fixture(book, ["The Fiery Cross"])
            with ZipFile(book, "a") as archive:
                archive.writestr("unused.txt", "not in reading order")
            (folder / "cover.jpg").write_bytes(b"fixture cover")
            db_path = root / "metadata.db"
            with sqlite3.connect(db_path) as db:
                db.executescript("""
                    CREATE TABLE books(id, title, path, series_index);
                    CREATE TABLE books_series_link(book, series);
                    CREATE TABLE series(id, name);
                    CREATE TABLE books_authors_link(id, book, author);
                    CREATE TABLE authors(id, name);
                    CREATE TABLE identifiers(book, type, val);
                    CREATE TABLE data(book, format, name);
                    INSERT INTO books VALUES (123, 'Outlander Collection', 'Fixture (123)', 1);
                    INSERT INTO authors VALUES (1, 'Diana Gabaldon');
                    INSERT INTO books_authors_link VALUES (1, 123, 1);
                    INSERT INTO data VALUES (123, 'EPUB', 'fixture');
                """)
            before = {p.relative_to(root): p.read_bytes() for p in root.rglob("*") if p.is_file()}
            command = [sys.executable, "-B", "-m", "metaagent.audit",
                       "--library", str(root), "--id", "123"]
            report = json.loads(subprocess.check_output(command))
            record = report["records"][0]
            self.assertEqual(record["comparisons"]["title_headings"]["status"], "differs")
            self.assertEqual(record["comparisons"]["author_bylines"]["status"], "unknown")
            self.assertEqual(record["comparisons"]["cover"]["status"], "unknown")
            self.assertIsNone(record["database"]["series_index"])
            self.assertEqual(record["comparisons"]["title_page_candidates"]["status"], "differs")
            self.assertIn("The Fiery Cross", subprocess.check_output(
                [*command, "--format", "markdown"], text=True
            ))
            after = {p.relative_to(root): p.read_bytes() for p in root.rglob("*") if p.is_file()}
            self.assertEqual(before, after)
