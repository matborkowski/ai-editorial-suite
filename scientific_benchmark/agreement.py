"""Offline, single-expert class agreement after both judgments are recorded."""

import argparse
import json
from datetime import date
from pathlib import Path

from scientific_benchmark.evaluation import CLASSES, require


def _index(rows, selected, exact):
    require(isinstance(rows, list), "Expected a list of judgments")
    result = {}
    for row in rows:
        require(isinstance(row, dict), "Invalid judgment")
        key = row.get("case_id")
        require(
            isinstance(key, str) and key.strip() and key not in result,
            "Invalid or duplicate ID",
        )
        require(row.get("label") in CLASSES, "Invalid class")
        for field in ("reviewer", "source_version", "criteria_version", "date"):
            value = row.get(field)
            require(
                isinstance(value, str) and value.strip(), "Missing judgment metadata"
            )
        require(
            date.fromisoformat(row["date"]).isoformat() == row["date"], "Use YYYY-MM-DD"
        )
        result[key] = row
    require(selected <= result.keys(), "Missing selected judgment")
    if exact:
        require(selected == result.keys(), "Unexpected R2 judgment")
    return result


def compare(data, allowed):
    require(isinstance(data, dict), "Expected a JSON object")
    split = data.get("split")
    require(split in ("development", "test"), "Invalid split")
    ids = data.get("selected")
    require(
        isinstance(ids, list) and ids and all(isinstance(k, str) for k in ids),
        "Invalid selection",
    )
    selected = set(ids)
    require(
        len(ids) == len(selected) and selected <= allowed,
        "Duplicate or out-of-split selection",
    )
    first = _index(data.get("r1"), selected, False)
    second = _index(data.get("r2"), selected, True)
    require(first.keys() <= allowed, "R1 outside split")
    require(len({row["reviewer"] for row in first.values()}) == 1, "Multiple reviewers")
    matrix = {a: dict.fromkeys(CLASSES, 0) for a in CLASSES}
    differences = []
    for key in sorted(selected):
        a, b = first[key], second[key]
        for field in ("reviewer", "source_version", "criteria_version"):
            require(a[field] == b[field], f"Mismatched {field}")
        gap = date.fromisoformat(b["date"]) - date.fromisoformat(a["date"])
        require(gap.days >= 7, "Reassessment before seven days")
        matrix[a["label"]][b["label"]] += 1
        if a["label"] != b["label"]:
            differences.append(key)
    n = len(ids)
    same = n - len(differences)
    # Integer marginal products avoid roundoff in the degenerate case.
    expected = sum(
        sum(matrix[c].values()) * sum(row[c] for row in matrix.values())
        for c in CLASSES
    )
    denominator = n * n - expected
    return {
        "scope": "single-expert intra-reviewer class agreement",
        "split": split,
        "pairs": n,
        "matches": same,
        "observed_agreement": same / n,
        "expected_agreement": expected / (n * n),
        "cohen_kappa": (same * n - expected) / denominator if denominator else None,
        "r1_by_r2": matrix,
        "class_discrepancies": differences,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    data = json.loads(args.input.read_text(encoding="utf-8-sig"))
    split = data.get("split") if isinstance(data, dict) else None
    require(split in ("development", "test"), "Invalid split")
    path = Path(__file__).with_name(f"{split}_cases.json")
    allowed = {r["case_id"] for r in json.loads(path.read_text(encoding="utf-8"))}
    report = compare(data, allowed)
    with args.output.open("x", encoding="utf-8") as out:
        json.dump(report, out, indent=2, allow_nan=False)
        out.write("\n")


if __name__ == "__main__":
    main()
