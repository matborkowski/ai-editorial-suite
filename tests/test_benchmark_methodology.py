from types import SimpleNamespace

import pytest

from examples import benchmark_methodology as benchmark
from src.editorial_pipeline.secure_pipeline import PipelineStatus


@pytest.mark.parametrize("case", benchmark.CASES, ids=lambda case: case.case_id)
def test_methodology_contract(case):
    result = benchmark.run_case(case)
    assert result.passed, result.checks


def test_benchmark_cli_reports_success(capsys):
    assert benchmark.main() == 0
    output = capsys.readouterr().out
    assert "not scientific accuracy" in output
    assert "Scenarios passed: 8/8" in output


def test_benchmark_cli_reports_failure(monkeypatch, capsys):
    monkeypatch.setattr(
        benchmark,
        "run_case",
        lambda case: benchmark.BenchmarkResult(
            case.case_id, (("contract_check", False),)
        ),
    )
    assert benchmark.main() == 1
    output = capsys.readouterr().out
    assert "Scenarios passed: 0/8" in output
    assert "Failed checks: contract_check" in output


def test_missing_reports_fail_contract(monkeypatch):
    monkeypatch.setattr(
        benchmark.ScreeningPipeline,
        "run",
        lambda *args: SimpleNamespace(status=PipelineStatus.FAILED, report=None),
    )
    result = benchmark.run_case(benchmark.CASES[0])
    assert not result.passed
    assert ("reports_available", False) in result.checks


def test_valid_reference_points_to_replicate_claim():
    response = benchmark.build_response("valid_reference", "B1", "B2", ("B1",))
    ref = response.findings[0].source_references[0]
    assert benchmark.SOURCE[ref.start_offset : ref.end_offset] == (
        "The repeated measurements were treated as independent experimental units."
    )
