import json
from types import SimpleNamespace

import pytest

from examples import evaluate_benchmark as benchmark
from src.editorial_pipeline.secure_pipeline import PipelineStatus


@pytest.mark.parametrize(
    ("expected", "observed", "counts", "metrics"),
    [
        (["A", "B"], ["A", "C"], (1, 1, 1), (0.5, 0.5, 0.5)),
        (["A"], [], (0, 0, 1), (None, 0.0, 0.0)),
        ([], ["A"], (0, 1, 0), (0.0, None, 0.0)),
        ([], [], (0, 0, 0), (None, None, None)),
        (["A", "B"], ["A"], (1, 0, 1), (1.0, 0.5, 2 / 3)),
    ],
)
def test_compare_findings(expected, observed, counts, metrics):
    result = benchmark.compare_findings(expected, observed)
    assert tuple(result[key] for key in ("tp", "fp", "fn")) == counts
    assert tuple(result[key] for key in ("precision", "recall", "f1")) == metrics
    assert result["matched"] == sorted(set(expected) & set(observed))
    assert result["unexpected"] == sorted(set(observed) - set(expected))
    assert result["missed"] == sorted(set(expected) - set(observed))


def test_benchmark_actual_corpus():
    result = benchmark.evaluate_benchmark()
    assert result["benchmark"] == "synthetic-v0.1"
    assert len(result["journal_config_sha256"]) == 64
    assert result["scientific_assessment"] == "not_assessed"
    assert result["overall"] == {
        "tp": 13,
        "fp": 0,
        "fn": 0,
        "precision": 1.0,
        "recall": 1.0,
        "f1": 1.0,
    }
    assert len(result["cases"]) == 6
    scientific = result["cases"][4]
    assert scientific["seeded_scientific_issues_not_evaluated"] == 3
    assert scientific["recall"] is None
    assert result["cases"][1]["matched"].count("COMP-006-FUNDING") == 1
    assert result["cases"][5]["matched"].count("COMP-006-FUNDING") == 1


@pytest.mark.parametrize("status", [PipelineStatus.FAILED, PipelineStatus.COMPLETED])
def test_benchmark_incomplete(monkeypatch, status):
    monkeypatch.setattr(
        benchmark.ScreeningPipeline,
        "run",
        lambda *args: SimpleNamespace(status=status, report=None),
    )
    with pytest.raises(benchmark.BenchmarkError):
        benchmark.evaluate_benchmark()


@pytest.mark.parametrize(("fp", "fn", "exit_code"), [(0, 0, 0), (1, 0, 1), (0, 1, 1)])
def test_cli_metrics(monkeypatch, capsys, fp, fn, exit_code):
    report = {"overall": {"fp": fp, "fn": fn}}
    monkeypatch.setattr(benchmark, "evaluate_benchmark", lambda: report)
    assert benchmark.main() == exit_code
    assert json.loads(capsys.readouterr().out) == report


def test_cli_failure(monkeypatch, capsys):
    def fail():
        raise benchmark.BenchmarkError("private diagnostic")

    monkeypatch.setattr(benchmark, "evaluate_benchmark", fail)
    assert benchmark.main() == 2
    output = capsys.readouterr().out
    assert "no metrics reported" in output
    assert "private diagnostic" not in output
