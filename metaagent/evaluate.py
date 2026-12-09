"""Score a review report against separately labeled works."""

import argparse
import json
from pathlib import Path

from .__main__ import normalize


def identity(record):
    if not record or not record.get("title") or not record.get("author"):
        return None
    return normalize(record["title"]), normalize(record["author"])


def predictions(record, label):
    matches = record.get("catalog_matches", [])
    corroborated = {
        (normalize(item["title"]), normalize(item["author"]))
        for item in record.get("author_corroboration", [])
    }
    candidate = identity(matches[0]) if len(matches) == 1 else None
    return {
        "baseline": identity(label.get("baseline")),
        "unique_heading": candidate,
        "unique_heading_and_byline": candidate if candidate in corroborated else None,
    }


def score(report, labels):
    keys = [item["path"] for item in report]
    if len(set(keys)) != len(keys) or set(keys) != set(labels):
        raise ValueError("labels must match the report paths exactly, with one record per path")

    cases = []
    for record in report:
        path = record["path"]
        label = labels[path]
        truth = identity(label.get("work"))
        if label.get("work") is not None and truth is None:
            raise ValueError(f"work label requires title and author: {path}")
        disposition = record["disposition"]
        outcomes = {}
        for method, guess in predictions(record, label).items():
            if truth is None:
                outcome = "unlabeled"
            elif method != "baseline" and disposition == "failed":
                outcome = "failed"
            elif guess is None:
                outcome = "abstained"
            else:
                outcome = "correct" if guess == truth else "incorrect"
            outcomes[method] = {"outcome": outcome, "prediction": guess}
        cases.append({"path": path, "disposition": disposition, "methods": outcomes})

    summary = {}
    for method in ("baseline", "unique_heading", "unique_heading_and_byline"):
        counts = dict.fromkeys(("correct", "incorrect", "abstained", "failed", "unlabeled"), 0)
        for case in cases:
            counts[case["methods"][method]["outcome"]] += 1
        labeled = len(cases) - counts["unlabeled"]
        attempted = counts["correct"] + counts["incorrect"]
        summary[method] = {
            **counts,
            "labeled": labeled,
            "attempted": attempted,
            "accuracy": counts["correct"] / labeled if labeled else None,
            "coverage": attempted / labeled if labeled else None,
            "precision": counts["correct"] / attempted if attempted else None,
        }
    return {"records": len(cases), "summary": summary, "cases": cases}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    parser.add_argument("labels", type=Path)
    args = parser.parse_args()
    try:
        report = json.loads(args.report.read_text(encoding="utf-8"))
        labels = json.loads(args.labels.read_text(encoding="utf-8"))
        result = score(report, labels)
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        parser.error(f"invalid evaluation data: {error}")
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
