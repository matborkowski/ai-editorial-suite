"""Offline scientific benchmark scorer. No provider calls; human adjudication required."""

import argparse
import json
import random
from collections import Counter
from pathlib import Path
from statistics import quantiles

EVALUATOR_VERSION = "0.5"
INCONCLUSIVE = ("insufficient_information", "not_assessed", "not_applicable")
ASSESSMENT_STATUSES = ("issues_detected", "no_issues_detected", *INCONCLUSIVE)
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


def _provenance(records):
    first = records[0].get("provenance") if records else None
    require(first is None or isinstance(first, dict), "Invalid provenance")
    require(
        all(r.get("provenance") == first for r in records), "Mixed record provenance"
    )
    return first


def evaluate(truth, records, split="test", repeats=3):
    require(split in ("test", "development"), "Invalid split")
    require(type(repeats) is int and repeats > 0, "Invalid repeats")
    provenance = _provenance(records)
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
    counts = Counter(
        inconclusive_positive=0,
        inconclusive_negative=0,
        inconclusive_assessments=0,
        negative_false_alarm_runs=0,
        clean_negative=0,
        missed_issue=0,
    )
    assessments = Counter()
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
                require(r["status"] != "not_run", "Unexecuted run has technical flags")
                tech[field + "_assessed"] += 1
                tech[field + "_true"] += int(val)
        findings = r.get("findings", [])
        require(isinstance(findings, list), "Findings must be a list")
        assessment = r.get("assessment_status")
        if r["status"] != "completed":
            require(not findings, "Unusable runs cannot contain scored findings")
            # A completed response can be rejected during human review.
            require(
                assessment is None
                or (
                    r["status"] == "invalid_output"
                    and assessment in ASSESSMENT_STATUSES
                ),
                "Invalid assessment status for unusable run",
            )
            counts["unusable_positive" if positive else "unusable_negative"] += 1
            per_case[key] = "unusable"
            continue
        require(
            r.get("schema_valid") is True and r.get("source_locations_valid") is True,
            "Completed run must pass schema and location checks",
        )
        require(r.get("adjudicated") is True, "Completed runs require adjudication")
        require(
            type(r.get("fabricated_data")) is bool,
            "Explicit fabrication assessment required",
        )
        require(
            assessment in ASSESSMENT_STATUSES,
            "Completed runs require original assessment_status; regenerate from checkpoint",
        )
        if findings:
            require(
                assessment in ("issues_detected", "insufficient_information"),
                "Assessment status contradicts findings",
            )
        else:
            require(
                assessment != "issues_detected", "Issues detected requires findings"
            )
        coverage = r.get("source_coverage")
        require(
            coverage in ("full", "partial", "none"),
            "Completed runs require source_coverage; regenerate from checkpoint",
        )
        require(coverage != "none" or not findings, "Findings require assessed blocks")
        counts["coverage_" + coverage] += 1
        assessments[assessment] += 1
        inconclusive = assessment in INCONCLUSIVE
        counts["inconclusive_assessments"] += int(inconclusive)
        # Keep M08 status statistics independent of M09 outcome handling.
        inconclusive = inconclusive or coverage != "full"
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
        if positive:
            counts["positive_completed"] += 1
            if matches:
                predicted = matches[0]["kind"]
            elif inconclusive:
                counts["inconclusive_positive"] += 1
                predicted = "IN"
            else:
                counts["missed_issue"] += 1
                predicted = "no_target_detected"
        else:
            counts["negative_completed"] += 1
            if any(f["outcome"] == "false_positive" for f in findings):
                counts["negative_false_alarm_runs"] += 1
                predicted = "false_alarm"
            elif inconclusive:
                counts["inconclusive_negative"] += 1
                predicted = "IN"
            else:
                counts["clean_negative"] += 1
                predicted = "no_false_alarm"
        matrix[target, predicted] += 1
        per_case[key] = predicted
    require(
        seen == expected,
        f"Missing {len(expected - seen)} run records; use explicit not_run records",
    )
    correct = counts["correct_detection"]
    wrong = counts["incorrect_classification"]
    missed = counts["missed_issue"] + counts["inconclusive_positive"]
    fp = counts["false_positive"]
    extra = counts["additional_valid_issue"]
    unavailable = counts["unusable_positive"]
    result = {
        "evaluator_version": EVALUATOR_VERSION,
        "provenance": provenance,
        "inputs_verified": False,
        "source_coverage_counts": {
            level: counts["coverage_" + level] for level in ("full", "partial", "none")
        },
        "incomplete_coverage_rate": ratio(
            counts["coverage_partial"] + counts["coverage_none"], counts["completed"]
        ),
        "assessment_status_counts": dict(assessments),
        "inconclusive_assessment_rate": ratio(
            counts["inconclusive_assessments"], counts["completed"]
        ),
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
            counts["clean_negative"],
            counts["clean_negative"] + counts["negative_false_alarm_runs"],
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


def _rates(report):
    for name, value in report.items():
        if name.startswith("target_") and isinstance(value, dict):
            for metric in ("precision", "recall", "f1"):
                yield f"{name}.{metric}", value[metric]
        elif name != "provenance" and (isinstance(value, float) or value is None):
            yield name, value
    for field in TECH:
        yield f"technical.{field}.rate", report["technical"][field]["rate"]


def _interval(values, total):
    if len(values) > 1:
        cuts = quantiles(values, n=40, method="inclusive")
        low, high = cuts[0], cuts[-1]
    else:
        low = high = values[0] if values else None
    return {"lower": low, "upper": high, "undefined": total - len(values)}


def evaluate_with_bootstrap(truth, records, split="test", repeats=3):
    """Apply M13-M14 to the same retained cases as the validated point report."""
    report = evaluate(truth, records, split, repeats)
    refs = {row["case_id"]: row for row in truth if row["split"] == split}
    groups = {key: [] for key in refs}
    for row in records:
        groups[row["case_id"]].append(row)
    ids = sorted(groups)
    total = 10_000
    seed = 42
    rng = random.Random(seed)
    samples = {name: [] for name, _ in _rates(report)}
    for _ in range(total):
        draw_truth = []
        draw_records = []
        # Distinct IDs preserve multiplicity without altering original records.
        for slot, key in enumerate(rng.choices(ids, k=len(ids))):
            draw_truth.append(dict(refs[key], case_id=str(slot)))
            draw_records.extend(dict(row, case_id=str(slot)) for row in groups[key])
        draw = evaluate(draw_truth, draw_records, split, repeats)
        for name, value in _rates(draw):
            if value is not None:
                samples[name].append(value)
    report["bootstrap"] = {
        "unit": "case_id",
        "replicates": total,
        "seed": seed,
        "confidence_level": 0.95,
        "method": "percentile_linear",
        "primary": "target_detection_end_to_end.recall",
        "intervals": {
            name: _interval(values, total) for name, values in samples.items()
        },
    }
    return report


def _verify_inputs(args, truth_bytes: bytes, records: list[dict]) -> bool:
    from scientific_benchmark import freeze
    from scientific_benchmark.adjudication import read_checkpoint, verify_final

    provenance = _provenance(records)
    pins = (args.checkpoint, args.approved_pin, args.manifest, args.manifest_pin)
    if not any(pins) and not (provenance and provenance.get("bound")):
        return False
    require(
        all(pins),
        "Bound records require checkpoint, approved pin, manifest and manifest pin",
    )
    state = read_checkpoint(args.checkpoint, approved_pin=args.approved_pin)
    identity = state["identity"]
    require(
        identity["split"] == args.split
        and identity["repeats"] == args.repeats
        and identity["manifest_sha256"] == args.manifest_pin,
        "Checkpoint and scoring inputs disagree",
    )
    manifest = freeze.verify(freeze.ROOT, args.manifest, args.manifest_pin)
    require(
        freeze.digest(truth_bytes)
        == manifest["sha256"]["scientific_benchmark/ground_truth.json"],
        "Frozen reference bytes changed",
    )
    verify_final(state, records)
    return True


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--truth", type=Path, default=Path(__file__).with_name("ground_truth.json")
    )
    p.add_argument("--records", type=Path, required=True)
    p.add_argument("--split", choices=["development", "test"], default="test")
    p.add_argument("--repeats", type=int, default=3)
    p.add_argument("--output", type=Path)
    p.add_argument("--checkpoint", type=Path)
    p.add_argument("--approved-pin")
    p.add_argument("--manifest", type=Path)
    p.add_argument("--manifest-pin")
    p.add_argument(
        "--bootstrap",
        action="store_true",
        help="Include M13-M14 case bootstrap intervals",
    )
    a = p.parse_args()
    if a.output is not None:
        from scientific_benchmark.private_paths import new_output

        a.output = new_output(a.output)
    score = evaluate_with_bootstrap if a.bootstrap else evaluate
    truth_bytes = a.truth.read_bytes()
    records = json.loads(a.records.read_bytes())
    verified = _verify_inputs(a, truth_bytes, records)
    report = score(json.loads(truth_bytes), records, a.split, a.repeats)
    report["inputs_verified"] = verified
    rendered = json.dumps(report, indent=2, allow_nan=False)
    if a.output:
        with a.output.open("x", encoding="utf-8") as stream:
            stream.write(rendered + "\n")
    else:
        print(rendered)


if __name__ == "__main__":
    main()
