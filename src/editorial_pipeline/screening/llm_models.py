"""Strict, provider-neutral schemas for LLM assessment responses.

The model is not allowed to assign finding IDs or evidence verification
statuses. Those are application responsibilities.
"""
from pydantic import BaseModel, ConfigDict, Field, model_validator

from src.editorial_pipeline.screening.context_builder import AssessmentContext
from src.editorial_pipeline.screening_models import (
    AssessmentCategory,
    AssessmentStatus,
    CategoryAssessment,
    Evidence,
    EvidenceStatus,
    Finding,
    Severity,
)


class LLMEvidence(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    block_id: str = Field(min_length=1)
    quote: str = Field(min_length=1)


class LLMFinding(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    severity: Severity
    title: str = Field(min_length=1, max_length=300)
    description: str = Field(min_length=1, max_length=4000)
    evidence: tuple[LLMEvidence, ...] = ()
    recommended_action: str = Field(min_length=1, max_length=2000)


class LLMAssessmentResponse(BaseModel):
    """Untrusted structured output returned by a language model."""

    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    status: AssessmentStatus
    summary: str = Field(default="", max_length=4000)
    findings: tuple[LLMFinding, ...] = ()
    assessed_block_ids: tuple[str, ...] = ()
    limitations: tuple[str, ...] = ()

    @model_validator(mode="after")
    def validate_status_and_ids(self):
        if len(self.assessed_block_ids) != len(set(self.assessed_block_ids)):
            raise ValueError("Duplicate assessed block identifiers")

        if self.status == AssessmentStatus.ISSUES_DETECTED and not self.findings:
            raise ValueError("Issues detected status requires findings")

        if self.status in {
            AssessmentStatus.NO_ISSUES_DETECTED,
            AssessmentStatus.NOT_ASSESSED,
            AssessmentStatus.NOT_APPLICABLE,
        } and self.findings:
            raise ValueError("Assessment status is incompatible with findings")

        return self


def validate_response_against_context(
    response: LLMAssessmentResponse,
    context: AssessmentContext,
) -> None:
    """Reject references outside the supplied context or invented quotations."""
    allowed_blocks = {block.block_id: block.text for block in context.blocks}
    supplied_ids = set(context.block_ids)

    if not set(response.assessed_block_ids).issubset(supplied_ids):
        raise ValueError("Assessment references a block not supplied to the model")

    for finding in response.findings:
        for evidence in finding.evidence:
            source = allowed_blocks.get(evidence.block_id)
            if source is None:
                raise ValueError("Evidence references a block not supplied to the model")
            if evidence.quote not in source:
                raise ValueError("Evidence quote is not an exact substring of the supplied block")


def to_category_assessment(
    response: LLMAssessmentResponse,
    context: AssessmentContext,
) -> CategoryAssessment:
    """Convert validated model output to the existing report model."""
    validate_response_against_context(response, context)

    findings = [
        Finding(
            finding_id=f"LLM-METH-{index:04d}",
            category=AssessmentCategory.METHODOLOGY,
            severity=item.severity,
            title=item.title,
            description=item.description,
            evidence=[
                Evidence(
                    block_id=evidence.block_id,
                    quote=evidence.quote,
                    status=EvidenceStatus.NOT_VERIFIED,
                )
                for evidence in item.evidence
            ],
            recommended_action=item.recommended_action,
        )
        for index, item in enumerate(response.findings, start=1)
    ]

    return CategoryAssessment(
        category=AssessmentCategory.METHODOLOGY,
        status=response.status,
        summary=response.summary,
        findings=findings,
        assessed_block_ids=list(response.assessed_block_ids),
        limitations=list(response.limitations),
    )
