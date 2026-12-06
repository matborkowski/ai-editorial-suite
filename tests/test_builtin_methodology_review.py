from types import SimpleNamespace

import pytest

from examples import builtin_methodology_review as review
from src.editorial_pipeline.secure_pipeline import PipelineStatus


@pytest.mark.parametrize(
    "case_id, status, count",
    [
        ("valid_reference", "issues_detected", 1),
        ("missing_information", "insufficient_information", 1),
        ("no_issues", "no_issues_detected", 0),
        ("invalid_offset", "not_assessed", 0),
        ("copied_source", "not_assessed", 0),
    ],
)
def test_builtin_methodology(case_id, status, count):
    result = review.screen_builtin_methodology(case_id)
    assert result["methodology_status"] == status
    assert len(result["findings"]) == count
    partial = status == "not_assessed"
    assert result["partial"] is partial
    assert (result["provenance"] is None) is partial
    assert result["summary"].status == (
        PipelineStatus.PARTIAL if partial else PipelineStatus.COMPLETED
    )
    if not partial:
        assert result["provenance"]["method"] == "simulated"
        assert result["error_code"] is None
    elif case_id == "copied_source":
        assert result["error_code"] == "output_rejected"
    else:
        assert result["error_code"] == "invalid_response"
    for finding in result["findings"]:
        assert "evidence" not in finding
        for reference in finding["references"]:
            assert reference["status"] == "verified"
            assert "quote" not in reference
    if case_id == "valid_reference":
        assert len(result["findings"][0]["references"]) == 1
        assert result["findings"][0]["finding_kind"] == "observed_issue"
    if case_id == "missing_information":
        assert not result["findings"][0]["references"]
        assert result["findings"][0]["finding_kind"] == "missing_information"


@pytest.mark.parametrize("case_id", ["../private.docx", b"upload", "public_denied"])
def test_unapproved_case_denied(monkeypatch, case_id):
    def forbidden(*args):
        pytest.fail("Unknown fixture reached document generation")

    monkeypatch.setattr(review, "build_document", forbidden)
    with pytest.raises(ValueError):
        review.screen_builtin_methodology(case_id)


def test_failed_screening_cleans_temporary_document(monkeypatch):
    paths = []

    def fail(self, path, request, config):
        paths.append(path)
        return SimpleNamespace(status=PipelineStatus.FAILED, report=None)

    monkeypatch.setattr(review.ScreeningPipeline, "run", fail)
    with pytest.raises(RuntimeError):
        review.screen_builtin_methodology("valid_reference")
    assert not paths[0].parent.exists()
