"""Strict, provider-neutral schemas for LLM assessment responses.

The model is not allowed to assign finding IDs or evidence verification
statuses. Those are application responsibilities.
"""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from src.editorial_pipeline.screening.context_builder import AssessmentContext
from src.editorial_pipeline.screening_models import (
    AssessmentCategory,
    AssessmentStatus,
    CategoryAssessment,
    Finding,
    Severity,
    SourceReference,
)

MAX_FINDINGS = 64
MAX_REFERENCES_PER_FINDING = 16
MAX_ASSESSED_BLOCKS = 1024
MAX_LIMITATIONS = 64
MAX_RESPONSE_BYTES = 256 * 1024

BlockIdentifier = Annotated[str, Field(min_length=1, max_length=128)]
LimitationText = Annotated[str, Field(min_length=1, max_length=1000)]


class LLMSourceReference(BaseModel):
    """A source pointer; manuscript wording is never copied into the finding."""

    model_config = ConfigDict(
        extra="forbid", strict=True, frozen=True, revalidate_instances="always"
    )

    block_id: BlockIdentifier
    start_offset: int = Field(ge=0)
    end_offset: int = Field(gt=0)
    rationale: str = Field(min_length=1, max_length=1000)

    @model_validator(mode="after")
    def validate_span(self):
        if self.end_offset <= self.start_offset:
            raise ValueError("Source reference end must exceed start")
        return self


class LLMFinding(BaseModel):
    model_config = ConfigDict(
        extra="forbid", strict=True, frozen=True, revalidate_instances="always"
    )

    severity: Severity
    finding_kind: Literal["observed_issue", "missing_information"] = "observed_issue"
    title: str = Field(min_length=1, max_length=300)
    description: str = Field(min_length=1, max_length=4000)
    source_references: tuple[LLMSourceReference, ...] = Field(
        default=(), max_length=MAX_REFERENCES_PER_FINDING
    )
    recommended_action: str = Field(min_length=1, max_length=2000)


class LLMAssessmentResponse(BaseModel):
    """Untrusted structured output returned by a language model."""

    model_config = ConfigDict(
        extra="forbid", strict=True, frozen=True, revalidate_instances="always"
    )

    status: AssessmentStatus
    summary: str = Field(default="", max_length=4000)
    findings: tuple[LLMFinding, ...] = Field(default=(), max_length=MAX_FINDINGS)
    assessed_block_ids: tuple[BlockIdentifier, ...] = Field(
        default=(), max_length=MAX_ASSESSED_BLOCKS
    )
    limitations: tuple[LimitationText, ...] = Field(
        default=(), max_length=MAX_LIMITATIONS
    )

    @model_validator(mode="after")
    def validate_status_and_ids(self):
        if len(self.assessed_block_ids) != len(set(self.assessed_block_ids)):
            raise ValueError("Duplicate assessed block identifiers")

        if self.status == AssessmentStatus.ISSUES_DETECTED and not self.findings:
            raise ValueError("Issues detected status requires findings")

        if (
            self.status
            in {
                AssessmentStatus.NO_ISSUES_DETECTED,
                AssessmentStatus.NOT_ASSESSED,
                AssessmentStatus.NOT_APPLICABLE,
            }
            and self.findings
        ):
            raise ValueError("Assessment status is incompatible with findings")

        if len(self.model_dump_json().encode("utf-8")) > MAX_RESPONSE_BYTES:
            raise ValueError("Response byte limit exceeded")

        return self


def validate_response_against_context(
    response: LLMAssessmentResponse,
    context: AssessmentContext,
) -> None:
    """Reject source pointers outside the supplied context or invalid spans."""
    allowed_blocks = {block.block_id: block.text for block in context.blocks}
    supplied_ids = set(context.block_ids)

    if not set(response.assessed_block_ids).issubset(supplied_ids):
        raise ValueError("Assessment references a block not supplied to the model")

    assessed_ids = set(response.assessed_block_ids)
    for finding in response.findings:
        if not assessed_ids:
            raise ValueError("Findings require an assessed source area")
        if finding.finding_kind == "observed_issue" and not finding.source_references:
            raise ValueError("Observed issue requires a source reference")
        for reference in finding.source_references:
            source = allowed_blocks.get(reference.block_id)
            if source is None:
                raise ValueError(
                    "Source reference points to a block not supplied to the model"
                )
            if reference.block_id not in assessed_ids:
                raise ValueError("Source reference is not in the assessed blocks")
            if reference.end_offset > len(source):
                raise ValueError("Source reference exceeds the supplied block length")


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
            finding_kind=item.finding_kind,
            title=item.title,
            description=item.description,
            source_references=[
                SourceReference(
                    block_id=reference.block_id,
                    start_offset=reference.start_offset,
                    end_offset=reference.end_offset,
                    rationale=reference.rationale,
                )
                for reference in item.source_references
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
