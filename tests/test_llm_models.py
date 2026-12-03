import pytest
from pydantic import ValidationError

from src.editorial_pipeline.screening.context_builder import AssessmentContext
from src.editorial_pipeline.screening.llm_models import (
    LLMAssessmentResponse,
    validate_response_against_context,
    to_category_assessment,
)
from src.editorial_pipeline.screening_models import (
    AssessmentStatus,
    BlockType,
    EvidenceStatus,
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


def test_valid_response_is_converted_with_unverified_evidence(context):
    response = LLMAssessmentResponse(
        status=AssessmentStatus.ISSUES_DETECTED,
        summary="The method description needs clarification.",
        assessed_block_ids=("B1",),
        findings=({
            "severity": Severity.MINOR,
            "title": "Instrument parameters missing",
            "description": "Operating conditions are not sufficiently described.",
            "evidence": ({
                "block_id": "B1",
                "quote": "Samples were analysed using ICP-MS.",
            },),
            "recommended_action": "Report the relevant instrument settings.",
        },),
    )

    assessment = to_category_assessment(response, context)

    assert assessment.category.value == "methodology"
    assert assessment.findings[0].finding_id == "LLM-METH-0001"
    assert assessment.findings[0].evidence[0].status == EvidenceStatus.NOT_VERIFIED


def test_rejects_assessed_block_not_supplied(context):
    response = LLMAssessmentResponse(
        status=AssessmentStatus.NO_ISSUES_DETECTED,
        assessed_block_ids=("B999",),
    )

    with pytest.raises(ValueError, match="not supplied"):
        validate_response_against_context(response, context)


def test_rejects_evidence_block_not_supplied(context):
    response = LLMAssessmentResponse(
        status=AssessmentStatus.ISSUES_DETECTED,
        assessed_block_ids=("B1",),
        findings=({
            "severity": Severity.MAJOR,
            "title": "Unsupported source",
            "description": "Test finding.",
            "evidence": ({"block_id": "B999", "quote": "invented"},),
            "recommended_action": "Review.",
        },),
    )

    with pytest.raises(ValueError, match="not supplied"):
        validate_response_against_context(response, context)


def test_rejects_invented_or_modified_quote(context):
    response = LLMAssessmentResponse(
        status=AssessmentStatus.ISSUES_DETECTED,
        assessed_block_ids=("B1",),
        findings=({
            "severity": Severity.MINOR,
            "title": "Quote mismatch",
            "description": "Test finding.",
            "evidence": ({
                "block_id": "B1",
                "quote": "Samples were analysed using LC-MS.",
            },),
            "recommended_action": "Review.",
        },),
    )

    with pytest.raises(ValueError, match="exact substring"):
        validate_response_against_context(response, context)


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
            status="no_issues_detected",
            findings=({
                "severity": Severity.MINOR,
                "title": "Finding",
                "description": "Description",
                "recommended_action": "Action",
            },),
        )


def test_missing_information_status_can_have_no_findings():
    response = LLMAssessmentResponse(
        status=AssessmentStatus.INSUFFICIENT_INFORMATION,
        limitations=("The extracted methods section is incomplete.",),
    )

    assessment = to_category_assessment(response, context)

    assert assessment.status == AssessmentStatus.INSUFFICIENT_INFORMATION
    assert assessment.findings == []
