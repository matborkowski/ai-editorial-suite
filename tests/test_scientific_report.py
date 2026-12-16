import copy
import json
import sys
from hashlib import sha256

import pytest

from scientific_benchmark import report
from scientific_benchmark.evaluation import evaluate_with_bootstrap


@pytest.fixture(scope="module")
def result():
    truth = [
        dict(case_id="hidden-id", split="development", expected_class="observed_issue")
    ]
    records = [
        dict(
            case_id="hidden-id",
            run=1,
            status="provider_error",
            findings=[],
            adjudicated=True,
        )
    ]
    return evaluate_with_bootstrap(truth, records, "development", 1)


def test_render(result):
    text = report.render(result)
    assert "End-to-end detection recall | 0.00% | 0.00% – 0.00% | 0" in text
    assert "specificity completed | N/A | N/A | 10000" in text
    assert "provider error | 1" in text
    assert "hidden-id" not in text
    assert "Single-expert exploratory evaluation" in text
    assert len(result["bootstrap"]["intervals"]) == 23


@pytest.mark.parametrize(
    "key,value",
    [
        ("bootstrap", None),
        ("planned_runs", 2),
        ("split", "mixed"),
        ("evaluator_version", "unknown"),
        ("source_coverage_counts", {"full": 1}),
    ],
)
def test_bad_input(result, key, value):
    with pytest.raises(ValueError):
        report.render(dict(result, **{key: value}))


@pytest.mark.parametrize(
    "key,value", [("lower", 1), ("undefined", -1), ("upper", 2), ("undefined", 10000)]
)
def test_bad_interval(result, key, value):
    bad = copy.deepcopy(result)
    bad["bootstrap"]["intervals"][report.PRIMARY][key] = value
    with pytest.raises(ValueError):
        report.render(bad)


def test_cli(result, tmp_path, monkeypatch):
    src = tmp_path / "input.json"
    out = tmp_path / "report.md"
    src.write_bytes(json.dumps(result).encode())
    monkeypatch.setattr(sys, "argv", ["report", str(src), str(out)])
    report.main()
    assert sha256(src.read_bytes()).hexdigest() in out.read_text(encoding="utf-8")
    with pytest.raises(FileExistsError):
        report.main()


@pytest.mark.parametrize(
    "key,field,value",
    [
        ("target_detection_end_to_end", "recall", 1.0),
        ("target_strict_completed", "precision", 0.0),
        ("target_detection_completed", "tp", 1),
        ("target_strict_end_to_end", "fn", 0),
        ("counts", "provider_error", -1),
        ("counts", "unusable_positive", 0),
    ],
)
def test_bad_estimate(result, key, field, value):
    bad = copy.deepcopy(result)
    bad[key][field] = value
    with pytest.raises(ValueError):
        report.render(bad)


def test_bad_completion_rate(result):
    with pytest.raises(ValueError):
        report.render(dict(result, completion_rate=1.0))


def test_mixed_report():
    truth = [
        dict(case_id=k, split="test", expected_class=label)
        for k, label in zip(
            "ABC", ["observed_issue", "missing_information", "no_issue"], strict=True
        )
    ]
    records = [
        dict(
            case_id=k,
            run=1,
            status="completed",
            adjudicated=True,
            schema_valid=True,
            source_locations_valid=True,
            source_coverage="full",
            fabricated_data=False,
            assessment_status="issues_detected",
            findings=[dict(kind="observed_issue", outcome=outcome)],
        )
        for k, outcome in zip(
            "ABC",
            ["correct_detection", "incorrect_classification", "false_positive"],
            strict=True,
        )
    ]
    data = evaluate_with_bootstrap(truth, records, repeats=1)
    assert "Detected targets: 2 of 2" in report.render(data)
    data["target_detection_end_to_end"]["recall"] = 0.0
    with pytest.raises(ValueError, match="recall"):
        report.render(data)
