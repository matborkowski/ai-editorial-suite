"""Render a private M16 evaluator JSON report as Markdown, offline."""

import argparse
import json
import re
from hashlib import sha256
from pathlib import Path

from scientific_benchmark.evaluation import (
    EVALUATOR_VERSION,
    TECH,
    metrics,
    ratio,
    require,
)

PRIMARY = "target_detection_end_to_end.recall"
RUNS = ("completed", "invalid_output", "provider_error", "not_run")
TARGETS = (
    "target_detection_end_to_end",
    "target_strict_end_to_end",
    "target_detection_completed",
    "target_strict_completed",
)
RATES = (
    "adjudicated_finding_precision",
    "target_class_accuracy_given_detection",
    "specificity_completed",
    "clean_negative_rate_all_planned",
    "completion_rate",
    "incomplete_coverage_rate",
    "inconclusive_assessment_rate",
    "repeat_target_agreement",
)


def percent(value):
    if value is None:
        return "N/A"
    require(type(value) in (float, int) and 0 <= value <= 1, "Invalid proportion")
    return f"{value:.2%}"


def _validate_totals(report):
    """Check estimates against event counts, independently of CI placement."""
    counts = report["counts"]
    coverage = report["source_coverage_counts"]
    require(set(coverage) == {"full", "partial", "none"}, "Invalid coverage categories")
    for value in [
        *counts.values(),
        *coverage.values(),
        report["cases"],
        report["repeats"],
        report["planned_runs"],
    ]:
        require(type(value) is int and value >= 0, "Invalid count")

    def count(key):
        return counts.get(key, 0)

    correct = count("correct_detection")
    wrong = count("incorrect_classification")
    missed = count("missed_issue") + count("inconclusive_positive")
    fp = count("false_positive")
    extra = count("additional_valid_issue")
    unavailable = count("unusable_positive")
    pos = correct + wrong + missed
    clean = count("clean_negative")
    alarms = count("negative_false_alarm_runs")
    neg = clean + alarms + count("inconclusive_negative")
    completed = count("completed")
    planned = report["planned_runs"]
    require(
        planned > 0
        and pos == count("positive_completed")
        and neg == count("negative_completed")
        and pos + neg == completed
        and alarms <= fp
        and completed + unavailable + count("unusable_negative") == planned,
        "Inconsistent outcome totals",
    )
    for key in TARGETS:
        strict = "strict" in key
        penalty = wrong if strict else 0
        lost = unavailable if key.endswith("end_to_end") else 0
        expected = metrics(
            correct + wrong - penalty, fp + penalty, missed + lost + penalty
        )
        for field, value in expected.items():
            actual = report[key][field]
            require(
                type(actual) is type(value) and actual == value,
                f"Inconsistent {key}.{field}",
            )
    expected_rates = {
        "completion_rate": ratio(completed, planned),
        "adjudicated_finding_precision": ratio(
            correct + wrong + extra, correct + wrong + extra + fp
        ),
        "target_class_accuracy_given_detection": ratio(correct, correct + wrong),
        "specificity_completed": ratio(clean, clean + alarms),
        "clean_negative_rate_all_planned": ratio(
            clean, neg + count("unusable_negative")
        ),
        "incomplete_coverage_rate": ratio(
            coverage["partial"] + coverage["none"], completed
        ),
        "inconclusive_assessment_rate": ratio(
            count("inconclusive_assessments"), completed
        ),
    }
    for key, value in expected_rates.items():
        require(report[key] == value, f"Inconsistent {key}")
    for key in TECH:
        field = report["technical"][key]
        a, b = field["true"], field["assessed"]
        require(
            type(a) is type(b) is int
            and 0 <= a <= b <= planned - count("not_run")
            and field["rate"] == ratio(a, b),
            "Invalid technical rate",
        )


def render(report):
    require(report["evaluator_version"] == EVALUATOR_VERSION, "Unsupported evaluator")
    require(report["split"] in ("development", "test"), "Invalid split")
    b = report.get("bootstrap")
    require(
        isinstance(b, dict)
        and b.get("primary") == PRIMARY
        and b["unit"] == "case_id"
        and b["replicates"] == 10000
        and b["seed"] == 42
        and b["confidence_level"] == 0.95
        and b["method"] == "percentile_linear",
        "Expected M16 --bootstrap report",
    )
    _validate_totals(report)
    counts = report["counts"]
    planned = report["planned_runs"]
    require(
        planned
        == report["cases"] * report["repeats"]
        == sum(counts.get(k, 0) for k in RUNS)
        and planned > 0,
        "Run totals disagree",
    )
    coverage = report["source_coverage_counts"]
    require(
        sum(coverage.values()) == counts.get("completed", 0), "Coverage totals disagree"
    )

    def interval(key, value):
        ci = b["intervals"][key]
        low, high, n = ci["lower"], ci["upper"], ci["undefined"]
        require(type(n) is int and 0 <= n <= 10000, "Invalid undefined count")
        if n == 10000:
            require(low is high is value is None, "Expected undefined metric")
            bounds = "N/A"
        else:
            require(
                low is not None and high is not None and low <= high, "Invalid bounds"
            )
            bounds = f"{percent(low)} – {percent(high)}"
        return f"{percent(value)} | {bounds} | {n}"

    lines = [
        "# AES scientific benchmark",
        "",
        "**Single-expert exploratory evaluation**",
        "",
        f"Split: {report['split']} · Evaluator: {EVALUATOR_VERSION} · Cases: {report['cases']} · Repeats: {report['repeats']} · Planned runs: {planned}",
        "",
        "## Primary outcome",
        "",
        "| Metric | Estimate | 95% CI | Undefined draws |",
        "|---|---:|---:|---:|",
    ]
    header = lines[-2:]
    target = report[TARGETS[0]]
    lines.extend(
        [
            f"| End-to-end detection recall | {interval(PRIMARY, target['recall'])} |",
            "",
            f"Detected targets: {target['tp']} of {target['tp'] + target['fn']} planned positive runs. Incorrect classifications count as detections. Unavailable positive runs remain in the denominator.",
            "",
            "## Run accounting",
            "",
            "| Status | Runs |",
            "|---|---:|",
        ]
    )
    for key in (
        *RUNS,
        "inconclusive_positive",
        "inconclusive_negative",
        "negative_false_alarm_runs",
    ):
        lines.append(f"| {key.replace('_', ' ')} | {counts.get(key, 0)} |")
    lines.extend(
        [
            "",
            "The last three rows are subsets of completed runs. Declared source coverage among completed runs: "
            + ", ".join(f"{key} {coverage[key]}" for key in ("full", "partial", "none"))
            + ".",
            "",
            "## Secondary outcomes",
            "",
            *header,
        ]
    )
    rates = {}
    for name in TARGETS:
        for metric in ("recall", "precision", "f1"):
            rates[f"{name}.{metric}"] = report[name][metric]
    rates.update({key: report[key] for key in RATES})
    rates.update(
        {f"technical.{key}.rate": report["technical"][key]["rate"] for key in TECH}
    )
    for key, value in rates.items():
        if key != PRIMARY:
            label = (
                key.replace("target_detection_", "Detection ")
                .replace("target_strict_", "Strict ")
                .replace("_", " ")
                .replace(".", " · ")
            )
            lines.append(f"| {label} | {interval(key, value)} |")
    lines.extend(
        [
            "",
            "## Technical assessments",
            "",
            "| Flag | True | Assessed | Unassessed (all planned) |",
            "|---|---:|---:|---:|",
        ]
    )
    for key in TECH:
        field = report["technical"][key]
        lines.append(
            f"| {key.replace('_', ' ')} | {field['true']} | {field['assessed']} | {planned - field['assessed']} |"
        )
    lines.extend(["", "## Input verification", ""])
    provenance = report.get("provenance")
    verified = report.get("inputs_verified") is True
    if verified:
        require(
            isinstance(provenance, dict) and provenance.get("bound") is True,
            "Missing verified provenance",
        )
        lines.append(
            "The evaluator checked the approved plan, checkpoint and frozen references."
        )
    else:
        lines.append("Offline inputs. Experiment and reference integrity unverified.")
    if provenance:
        for key in ("plan_pin", "checkpoint_state_sha256", "manifest_sha256"):
            value = provenance.get(key)
            if value is None and not verified:
                continue
            require(
                isinstance(value, str) and re.fullmatch("[0-9a-f]{64}", value),
                "Invalid provenance digest",
            )
            lines.append(f"- {key.replace('_', ' ')} `{value}`")
    lines.extend(
        [
            "",
            "## Interpretation",
            "",
            "Case-level percentile bootstrap with 10,000 draws and seed 42. Each draw keeps all repeats together. Undefined draws are omitted separately per metric. N/A means undefined.",
            "",
            "Strict scoring requires the correct class. Conditional specificity excludes unresolved negatives. Technical rates use assessed flags only.",
            "",
            "Synthetic cases and one reviewer limit generalization. Independent validation remains pending. No pass threshold applies. Editorial decisions remain with the editor.",
        ]
    )
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    require(
        not args.output.resolve().is_relative_to(Path(__file__).resolve().parents[1]),
        "Keep reports outside the repository",
    )
    raw = args.source.read_bytes()
    text = render(json.loads(raw))
    with args.output.open("x", encoding="utf-8") as file:
        file.write(text + f"\nEvaluator JSON SHA-256: `{sha256(raw).hexdigest()}`\n")


if __name__ == "__main__":
    main()
