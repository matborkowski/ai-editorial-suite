import pytest
from pydantic import ValidationError

from src.editorial_pipeline.screening.context_builder import AssessmentContext
from src.editorial_pipeline.screening.llm_models import (
    LLMAssessmentResponse,
    to_category_assessment,
    validate_response_against_context,
)
from src.editorial_pipeline.screening_models import (
    AssessmentStatus,
    BlockType,
    Severity,
    TextBlock,
)


@pytest.fixture
def context():
    return AssessmentContext(
        assessment="methodology",
        manuscript_id="MS-001",
        blocks=(
            TextBlock(
                block_id="B1",
                section="methods",
                block_type=BlockType.PARAGRAPH,
                text="Samples were analysed using ICP-MS.",
            ),
            TextBlock(
                block_id="B2",
                section="results",
                block_type=BlockType.PARAGRAPH,
                text="The recovery was 98%.",
            ),
        ),
    )


def test_valid_response_uses_offsets_not_manuscript_quotes(context):
    response = LLMAssessmentResponse(
        status=AssessmentStatus.ISSUES_DETECTED,
        summary="The method description needs clarification.",
        assessed_block_ids=("B1",),
        findings=(
            {
                "severity": Severity.MINOR,
                "title": "Instrument parameters missing",
                "description": "Operating conditions are not sufficiently described.",
                "source_references": (
                    {
                        "block_id": "B1",
                        "start_offset": 0,
                        "end_offset": 35,
                        "rationale": "This sentence describes the instrument but omits operating settings.",
                    },
                ),
                "recommended_action": "Report the relevant instrument settings.",
            },
        ),
    )

    assessment = to_category_assessment(response, context)

    assert assessment.category.value == "methodology"
    assert assessment.findings[0].finding_id == "LLM-METH-0001"
    reference = assessment.findings[0].source_references[0]
    assert reference.block_id == "B1"
    assert reference.start_offset == 0
    assert reference.end_offset == 35
    assert not assessment.findings[0].evidence


def test_rejects_assessed_block_not_supplied(context):
    response = LLMAssessmentResponse(
        status=AssessmentStatus.NO_ISSUES_DETECTED,
        assessed_block_ids=("B999",),
    )
    with pytest.raises(ValueError, match="not supplied"):
        validate_response_against_context(response, context)


def test_rejects_source_reference_block_not_supplied(context):
    response = LLMAssessmentResponse(
        status=AssessmentStatus.ISSUES_DETECTED,
        assessed_block_ids=("B1",),
        findings=(
            {
                "severity": Severity.MAJOR,
                "title": "Unsupported source",
                "description": "Test finding.",
                "source_references": (
                    {
                        "block_id": "B999",
                        "start_offset": 0,
                        "end_offset": 5,
                        "rationale": "Test.",
                    },
                ),
                "recommended_action": "Review.",
            },
        ),
    )
    with pytest.raises(ValueError, match="not supplied"):
        validate_response_against_context(response, context)


def test_rejects_source_reference_outside_block(context):
    response = LLMAssessmentResponse(
        status=AssessmentStatus.ISSUES_DETECTED,
        assessed_block_ids=("B1",),
        findings=(
            {
                "severity": Severity.MINOR,
                "title": "Out of range",
                "description": "Test finding.",
                "source_references": (
                    {
                        "block_id": "B1",
                        "start_offset": 0,
                        "end_offset": 999,
                        "rationale": "Test.",
                    },
                ),
                "recommended_action": "Review.",
            },
        ),
    )
    with pytest.raises(ValueError, match="exceeds"):
        validate_response_against_context(response, context)


def test_rejects_invalid_offset_order():
    with pytest.raises(ValidationError, match="end must exceed start"):
        LLMAssessmentResponse(
            status=AssessmentStatus.ISSUES_DETECTED,
            findings=(
                {
                    "severity": Severity.MINOR,
                    "title": "Invalid range",
                    "description": "Test.",
                    "source_references": (
                        {
                            "block_id": "B1",
                            "start_offset": 10,
                            "end_offset": 5,
                            "rationale": "Test.",
                        },
                    ),
                    "recommended_action": "Review.",
                },
            ),
        )


def test_rejects_unexpected_model_fields():
    with pytest.raises(ValidationError):
        LLMAssessmentResponse(
            status=AssessmentStatus.NO_ISSUES_DETECTED,
            confidence=0.99,
        )


def test_rejects_issues_status_without_findings():
    with pytest.raises(ValidationError, match="requires findings"):
        LLMAssessmentResponse(status=AssessmentStatus.ISSUES_DETECTED)


def test_rejects_findings_with_no_issues_status():
    with pytest.raises(ValidationError, match="incompatible"):
        LLMAssessmentResponse(
            status=AssessmentStatus.NO_ISSUES_DETECTED,
            findings=(
                {
                    "severity": Severity.MINOR,
                    "title": "Finding",
                    "description": "Description",
                    "recommended_action": "Action",
                },
            ),
        )


def test_missing_information_status_can_have_no_findings(context):
    response = LLMAssessmentResponse(
        status=AssessmentStatus.INSUFFICIENT_INFORMATION,
        limitations=("The extracted methods section is incomplete.",),
    )
    assessment = to_category_assessment(response, context)
    assert assessment.status == AssessmentStatus.INSUFFICIENT_INFORMATION
    assert assessment.findings == []
