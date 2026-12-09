# MOBI import and series metadata

The disposable fixture probe ran on the Ubuntu host on December 9, 2026. It used
the local CWA v4.0.8 image
`sha256:43505abb1b0e926fbbbbfb7194422f934fbc8c0aba650e4287fbfef60097ab8b`
and reported Calibre 9.1. The container had networking disabled and no host
mounts.

| Fixture check | Observed result |
| --- | --- |
| EPUB import | Record contained Fixture Series, index 4.5. |
| EPUB embedding | Ebook read-back contained Fixture Revised, index 5.5. |
| EPUB to MOBI 6 conversion and import | Title and author survived. No series name appeared in ebook or database read-back. The database reported its default index of 1.0. |
| MOBI embedding after setting series | Database held Fixture Revised, index 5.5. Ebook read-back showed no series. |
| EPUB followed by same-title/author MOBI with `--automerge new_record` | One ID held both formats. CLI reported a merge. |
| Two imports of the same MOBI with explicit series fields, `--automerge disabled`, and `--duplicates` | ID 1 held Fixture Series, index 4.5. ID 2 held Fixture Series, index 5.5. Both records listed their own MOBI path. |

Calibre logged temporary-file errors from page counting. The process reached
the final database read-back and returned both records. Page counts remain
unverified. The two MOBI inputs were the same synthetic file, so the test
measures import behavior and field preservation. Identity accuracy needs a
separate labeled dataset.

## Implication for CWA integration

Keep MOBI as the library format. Capture identity and series evidence before
conversion and carry verified series fields into Calibre through supported
database-level commands. Preserve untouched source files separately.

CWA v4.0.8's ebook ingest command supplies `--automerge` and the library
path. It does not pass `--series`, `--series-index`, or `--duplicates` for
ebook imports. The tested CLI command therefore establishes a possible
controlled import path. It does not establish support for passing those
fields through a normal CWA drop-folder import.

Before selecting a production write path, test the CWA UI on a disposable
library and verify how a CLI-created record becomes visible and how to
coordinate writers. Keep production automation gated on labeled dry-run
results and explicit approval.

[CWA v4.0.8 ingest implementation](https://github.com/crocodilestick/Calibre-Web-Automated/blob/v4.0.8/scripts/ingest_processor.py)
[Calibre 9.1 add implementation](https://github.com/kovidgoyal/calibre/blob/v9.1.0/src/calibre/db/cli/cmd_add.py)
