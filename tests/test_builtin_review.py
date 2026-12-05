from types import SimpleNamespace

import pytest

from examples import builtin_review
from examples.generate_benchmark import CASES
from src.editorial_pipeline.secure_pipeline import PipelineStatus


@pytest.mark.parametrize("case", CASES, ids=lambda case: case.filename)
def test_builtin_case(case):
    result = builtin_review.screen_builtin_case(case.filename)
    assert result["summary"].total_findings == len(case.expected_findings)
    assert sorted(f["id"] for f in result["findings"]) == sorted(case.expected_findings)
    assert sum(result["severity_counts"].values()) == len(case.expected_findings)
    assert result["scientific_issues_not_assessed"] == case.scientific_issues
    assert all(
        e["status"] == "verified"
        for finding in result["findings"]
        for e in finding["evidence"]
    )


@pytest.mark.parametrize("name", ["../private.docx", "private.docx", b"upload"])
def test_unknown_case_denied(monkeypatch, name):
    def forbidden(*args):
        pytest.fail("Unknown fixture reached document generation")

    monkeypatch.setattr(builtin_review, "build_manuscript", forbidden)
    with pytest.raises(ValueError):
        builtin_review.screen_builtin_case(name)


@pytest.mark.parametrize("status", [PipelineStatus.FAILED, PipelineStatus.COMPLETED])
def test_failure_cleanup(monkeypatch, status):
    paths = []

    def fail(self, path, request, config):
        paths.append(path)
        return SimpleNamespace(status=status, report=None)

    monkeypatch.setattr(builtin_review.ScreeningPipeline, "run", fail)
    with pytest.raises(RuntimeError):
        builtin_review.screen_builtin_case(CASES[0].filename)
    assert not paths[0].parent.exists()
