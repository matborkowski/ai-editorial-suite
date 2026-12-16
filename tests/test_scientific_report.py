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
