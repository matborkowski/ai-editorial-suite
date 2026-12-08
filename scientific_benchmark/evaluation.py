"""Offline scientific benchmark scorer. No provider calls; human adjudication required."""

import argparse
import json
from collections import Counter
from pathlib import Path

CLASSES = ("observed_issue", "missing_information", "no_issue")
OUTCOMES = (
    "correct_detection",
    "incorrect_classification",
    "false_positive",
    "additional_valid_issue",
)
TECH = ("schema_valid", "source_locations_valid", "fabricated_data")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def ratio(a, b):
    return a / b if b else None


def metrics(tp, fp, fn):
    return {
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "precision": ratio(tp, tp + fp),
        "recall": ratio(tp, tp + fn),
        "f1": ratio(2 * tp, 2 * tp + fp + fn),
    }


def evaluate(truth, records, split="test", repeats=3):
    require(split in ("test", "development"), "Invalid split")
    require(type(repeats) is int and repeats > 0, "Invalid repeats")
    refs = {r["case_id"]: r for r in truth if r["split"] == split}
    require(
        len(refs) == sum((r["split"] == split for r in truth)), "Duplicate reference ID"
    )
    require(bool(refs), "Empty split")
    require(
        all((r["expected_class"] in CLASSES for r in refs.values())),
        "Invalid reference class",
    )
    expected = {(c, run) for c in refs for run in range(1, repeats + 1)}
    seen = set()
    counts = Counter()
    tech = Counter()
    per_case = {}
    matrix = Counter()
    for r in records:
        key = (r["case_id"], r["run"])
        require(
            type(r["run"]) is int and key in expected and (key not in seen),
            f"Unexpected/duplicate run: {key}",
        )
        seen.add(key)
        target = refs[key[0]]["expected_class"]
        positive = target != "no_issue"
        require(
            r["status"] in ("completed", "invalid_output", "provider_error", "not_run"),
            "Invalid run status",
        )
        counts[r["status"]] += 1
        for field in TECH:
            val = r.get(field)
            require(
                val is None or type(val) is bool, f"Invalid technical flag: {field}"
            )
            if val is not None:
                tech[field + "_assessed"] += 1
                tech[field + "_true"] += int(val)
        findings = r.get("findings", [])
        require(isinstance(findings, list), "Findings must be a list")
        if r["status"] != "completed":
            require(not findings, "Unusable runs cannot contain scored findings")
            counts["unusable_positive" if positive else "unusable_negative"] += 1
            per_case[key] = "unusable"
            continue
        require(
            r.get("schema_valid") is True
            and r.get("source_locations_valid") is not False,
            "Completed run must pass schema and location checks",
        )
        require(r.get("adjudicated") is True, "Completed runs require adjudication")
        require(
            all(
                (
                    f["outcome"] in OUTCOMES and f["kind"] in CLASSES[:2]
                    for f in findings
                )
            ),
            "Invalid finding",
        )
        matches = [f for f in findings if f["outcome"] in OUTCOMES[:2]]
        require(
            len(matches) <= int(positive),
            "Only one target match per case; adjudicate duplicates separately",
        )
        if matches:
            f = matches[0]
            require(
                (f["kind"] == target) == (f["outcome"] == "correct_detection"),
                "Classification contradiction",
            )
        for f in findings:
            counts[f["outcome"]] += 1
        alarms = sum((f["outcome"] == "false_positive" for f in findings))
        if positive:
            counts["positive_completed"] += 1
            counts["missed_issue"] += int(not matches)
            predicted = matches[0]["kind"] if matches else "no_target_detected"
        else:
            counts["negative_completed"] += 1
            counts["clean_negative"] += int(alarms == 0)
            predicted = "false_alarm" if alarms else "no_false_alarm"
        matrix[target, predicted] += 1
        per_case[key] = predicted
    require(
        seen == expected,
        f"Missing {len(expected - seen)} run records; use explicit not_run records",
    )
    correct = counts["correct_detection"]
    wrong = counts["incorrect_classification"]
    missed = counts["missed_issue"]
    fp = counts["false_positive"]
    extra = counts["additional_valid_issue"]
    unavailable = counts["unusable_positive"]
    result = {
        "split": split,
        "repeats": repeats,
        "cases": len(refs),
        "planned_runs": len(expected),
        "human_verified_references": sum(
            (r.get("human_verified") is True for r in refs.values())
        ),
        "counts": dict(counts),
        "target_detection_completed": metrics(correct + wrong, fp, missed),
        "target_strict_completed": metrics(correct, fp + wrong, missed + wrong),
        "target_detection_end_to_end": metrics(
            correct + wrong, fp, missed + unavailable
        ),
        "target_strict_end_to_end": metrics(
            correct, fp + wrong, missed + wrong + unavailable
        ),
        "adjudicated_finding_precision": ratio(
            correct + wrong + extra, correct + wrong + extra + fp
        ),
        "target_class_accuracy_given_detection": ratio(correct, correct + wrong),
        "specificity_completed": ratio(
            counts["clean_negative"], counts["negative_completed"]
        ),
        "clean_negative_rate_all_planned": ratio(
            counts["clean_negative"],
            counts["negative_completed"] + counts["unusable_negative"],
        ),
        "completion_rate": ratio(counts["completed"], len(expected)),
        "technical": {
            f: {
                "true": tech[f + "_true"],
                "assessed": tech[f + "_assessed"],
                "rate": ratio(tech[f + "_true"], tech[f + "_assessed"]),
            }
            for f in TECH
        },
        "target_outcome_matrix": [
            {"expected": a, "outcome": b, "count": n}
            for (a, b), n in sorted(matrix.items())
        ],
        "repeat_target_agreement": ratio(
            sum(
                (
                    len({per_case[c, i] for i in range(1, repeats + 1)}) == 1
                    for c in refs
                    if all(
                        (per_case[c, i] != "unusable" for i in range(1, repeats + 1))
                    )
                )
            ),
            sum(
                (
                    all((per_case[c, i] != "unusable" for i in range(1, repeats + 1)))
                    for c in refs
                )
            ),
        )
        if repeats > 1
        else None,
    }
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--truth", type=Path, default=Path(__file__).with_name("ground_truth.json")
    )
    p.add_argument("--records", type=Path, required=True)
    p.add_argument("--split", choices=["development", "test"], default="test")
    p.add_argument("--repeats", type=int, default=3)
    p.add_argument("--output", type=Path)
    a = p.parse_args()
    report = evaluate(
        json.loads(a.truth.read_text(encoding="utf-8")),
        json.loads(a.records.read_text(encoding="utf-8")),
        a.split,
        a.repeats,
    )
    rendered = json.dumps(report, indent=2, allow_nan=False)
    if a.output:
        a.output.write_text(rendered + "\n", encoding="utf-8")
    else:
        print(rendered)


if __name__ == "__main__":
    main()
