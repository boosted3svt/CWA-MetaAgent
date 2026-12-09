# CWA Metadata Agent

The first prototype reviews work-title candidates from EPUB and MOBI inputs. It uses Python 3.11 or newer and the standard library. MOBI inputs also need Calibre
`ebook-convert` on PATH. It reads
explicitly selected files, uses an offline candidate catalog, and writes JSON
to standard output.

The candidate catalog is a JSON list. Each record needs a title and source and can include an author.

```json
[
  {"title": "The Fiery Cross", "author": "Diana Gabaldon", "source": "your manually verified catalog"},
  {"title": "Drums of Autumn", "author": "Diana Gabaldon", "source": "your manually verified catalog"}
]
```

```sh
python3 -B -m metaagent --catalog candidates.json book.epub > review.json
python3 -B -m unittest discover -s tests -v
```

The report includes the original embedded title and authors, SHA-256, sampled
heading locations, matching catalog records, and any candidate title diff. A
match from a heading remains a review item because an excerpt, contents page,
or collection can mention the same title. The collector examines up to eight
spine items and reads up to 512 KiB per archive member. Every input is hashed
in full. Invalid or unsupported inputs produce a failed record and a nonzero
exit status.

Author corroboration checks a catalog author against an explicit “By …”
paragraph in the same sampled member as a matching heading. This is an
additional clue for human review. The parser currently handles UTF-8
HTML/XHTML and exact normalized title and author comparisons.

MOBI inputs up to 64 MiB are copied to temporary storage and converted with
a 60-second timeout and a temporary Calibre profile. The report identifies
headings and bylines as evidence from the converted EPUB and labels
converted package metadata separately. Conversion can change document
structure or insert metadata-derived text. The report therefore omits the
original-title diff for MOBI until original embedded metadata can be read
separately. Temporary files are removed at the end of the attempt.

Edition and series resolution, provider replay, and validated writes remain
future steps. Keep the report outside the live library and ingest folder.

See [disposable Calibre results](experiments/calibre-9.1-results.md) for the
verified MOBI import and series-field behavior.

## Run a dry-run against Calibre

On the Ubuntu Docker host, clone once and run the audit from the checkout.
Keep the reports under the ignored `reports/` directory.

```sh
git clone https://github.com/boosted3svt/CWA-MetaAgent.git
cd CWA-MetaAgent
mkdir -p reports
bash experiments/audit-library.sh --limit 10 --format markdown > reports/library-audit.md
# Optional. Replace these example IDs with your Calibre book IDs.
bash experiments/audit-library.sh --id 123 --id 456 > reports/library-audit.json
```

From the checkout, run `git pull --ff-only` to get later updates.

The launcher discovers the image and library bind mount from the running CWA
container. Set `CWA_CONTAINER` if you renamed it. Set `CWA_LIBRARY` to the
host folder of a readable library snapshot if the database is on a separate
mount or SQLite cannot open the live database read-only. Prefer a consistent
snapshot or run during quiet ingest periods because ebook paths can change
after the database inventory is read.

The launcher uses the existing image without pulling, starts one temporary
container with networking disabled, mounts the code and library read-only,
and uses a temporary filesystem for Calibre conversion. It reads the Calibre
9.1 inventory with SQLite in read-only mode. The Markdown report compares
the database title, authors, ISBN and cover with sampled ebook evidence.
JSON also includes series/index from the database, sampled evidence locations,
embedded identifiers, SHA-256 hashes and aggregate counts. A book gets at most
one scan, preferring EPUB when present and otherwise using MOBI.

Cover evidence is a byte comparison, including a conversion caveat for MOBI.
Two images may look identical and have different hashes. This version does
not perform OCR or infer identity from cover art. A valid ISBN can identify
another work or edition mentioned in the book. Title headings and bylines are
limited to the first eight spine items and may miss visually styled MOBI title
pages. Disagreement flags require review and agreement does not establish
ground truth. Report files may contain titles, names and short excerpts.

## Evaluate labeled reports

```sh
python3 -B -m experiments.synthetic_evaluation
python3 -B -m metaagent.evaluate review.json labels.json
```

The evaluation command scores reports from the candidate-review CLI.
`labels.json` maps each exact report path to a `work` object with `title` and
`author`, and optionally a `baseline` object with the existing title and
author. Use `"work": null` where identity is unknown. The synthetic report
compares baseline, unique title heading, and unique heading with matching
byline. Its deliberately small development fixtures are not a real-library
accuracy measurement.

### Compare title-page coverage across audit runs

The Markdown summary counts books with heading evidence and books with
title-and-author pairs. A pair can come from an ordinary paragraph followed by
an explicit byline on a short opening document, or two adjacent lines in a
short document marked as a title page. Each pair includes its source member
and extraction rule. The scanner also counts sampled HTML documents containing
images and no visible text. Such pages would need visual inspection or OCR.

Rerun the same selection into a new report to compare coverage. A human can
check the printed title and author on the corresponding page to measure
candidate correctness. Both counts matter when assessing the extraction rule.
