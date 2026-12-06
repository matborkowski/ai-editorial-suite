import pytest
from pydantic import ValidationError

from src.editorial_pipeline.screening.llm_models import (
    MAX_ASSESSED_BLOCKS,
    MAX_FINDINGS,
    MAX_LIMITATIONS,
    MAX_REFERENCES_PER_FINDING,
    LLMAssessmentResponse,
    LLMFinding,
    LLMSourceReference,
)
from src.editorial_pipeline.screening_models import (
    AssessmentCategory,
    AssessmentProvenance,
    AssessmentStatus,
    CategoryAssessment,
    Severity,
)


def finding(**updates):
    values = {
        "severity": Severity.MINOR,
        "title": "Synthetic issue",
        "description": "Synthetic description",
        "recommended_action": "Clarify.",
    }
    return LLMFinding(**(values | updates))


def provenance(**updates):
    values = {
        "prompt_version": "methodology-v1",
        "response_schema_version": "methodology-response-v2",
        "supplied_block_count": 2,
        "assessed_block_count": 1,
    }
    return AssessmentProvenance(**(values | updates))


def test_rejects_too_many_findings():
    with pytest.raises(ValidationError):
        LLMAssessmentResponse(
            status=AssessmentStatus.ISSUES_DETECTED,
            findings=(finding(),) * (MAX_FINDINGS + 1),
        )


def test_rejects_too_many_references():
    reference = LLMSourceReference(
        block_id="B1", start_offset=0, end_offset=1, rationale="Synthetic."
    )
    with pytest.raises(ValidationError):
        finding(source_references=(reference,) * (MAX_REFERENCES_PER_FINDING + 1))


def test_rejects_too_many_assessed_blocks():
    with pytest.raises(ValidationError):
        LLMAssessmentResponse(
            status=AssessmentStatus.NO_ISSUES_DETECTED,
            assessed_block_ids=tuple(str(i) for i in range(MAX_ASSESSED_BLOCKS + 1)),
        )


@pytest.mark.parametrize(
    "limitations",
    [("x",) * (MAX_LIMITATIONS + 1), ("x" * 1001,), ("",)],
)
def test_rejects_invalid_limitations(limitations):
    with pytest.raises(ValidationError):
        LLMAssessmentResponse(
            status=AssessmentStatus.INSUFFICIENT_INFORMATION,
            limitations=limitations,
        )


def test_rejects_oversized_serialized_response():
    item = finding(description="😀" * 4000)
    with pytest.raises(ValidationError, match="Response byte limit"):
        LLMAssessmentResponse(
            status=AssessmentStatus.ISSUES_DETECTED, findings=(item,) * MAX_FINDINGS
        )


@pytest.mark.parametrize("block_id", ["", "x" * 129])
def test_rejects_invalid_block_identifier(block_id):
    with pytest.raises(ValidationError):
        LLMAssessmentResponse(
            status=AssessmentStatus.NO_ISSUES_DETECTED,
            assessed_block_ids=(block_id,),
        )


def test_rejects_provenance_counts_above_supplied():
    with pytest.raises(ValidationError, match="exceeds"):
        provenance(assessed_block_count=3)


def test_rejects_simulation_provenance_for_other_category():
    with pytest.raises(ValidationError, match="requires methodology"):
        CategoryAssessment(
            category=AssessmentCategory.CONSISTENCY,
            assessed_block_ids=["B1"],
            provenance=provenance(),
        )


def test_rejects_provenance_count_mismatch():
    with pytest.raises(ValidationError, match="does not match"):
        CategoryAssessment(
            category=AssessmentCategory.METHODOLOGY,
            assessed_block_ids=[],
            provenance=provenance(),
        )


def test_rejects_provider_claim_of_real_assessment():
    with pytest.raises(ValidationError):
        provenance(method="llm", provider_id="external")


def test_provider_response_cannot_assign_provenance():
    with pytest.raises(ValidationError):
        LLMAssessmentResponse(
            status=AssessmentStatus.NO_ISSUES_DETECTED, provenance=provenance()
        )
