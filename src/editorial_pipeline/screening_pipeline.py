import logging
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from src.editorial_pipeline.privacy_models import (
    ProcessingRequest,
)
from src.editorial_pipeline.screening.context_builder import build_methodology_context
from src.editorial_pipeline.screening.deterministic_engine import (
    DeterministicScreeningEngine,
)
from src.editorial_pipeline.screening.evidence_verifier import EvidenceVerifier
from src.editorial_pipeline.screening.llm_invocation import invoke_demo_methodology
from src.editorial_pipeline.screening.llm_models import (
    LLMAssessmentResponse,
    to_category_assessment,
)
from src.editorial_pipeline.screening.llm_output_guard import LLMOutputGuard
from src.editorial_pipeline.screening.llm_provider import LLMProvider
from src.editorial_pipeline.screening.llm_request import build_methodology_request
from src.editorial_pipeline.screening_models import (
    AssessmentCategory,
    AssessmentProvenance,
    AssessmentStatus,
    CategoryAssessment,
    JournalConfig,
    ManuscriptData,
    ScreeningReport,
)
from src.editorial_pipeline.secure_pipeline import (
    PipelineResult,
    PipelineStatus,
    SecurePipeline,
)

log = logging.getLogger(__name__)


class ScreeningSummary(BaseModel):
    """Allowlisted aggregate output; not a manuscript report or export."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    status: PipelineStatus
    total_findings: int = Field(ge=0)
    human_verification_required: bool = True
    assessment_statuses: dict[AssessmentCategory, AssessmentStatus] = Field(
        default_factory=dict
    )


class SimulatedScreeningSummary(ScreeningSummary):
    """Aggregate output explicitly marked as a simulated methodology result."""

    methodology_simulated: Literal[True] = True


class ScreeningPipelineResult(BaseModel):
    ingestion: PipelineResult
    status: PipelineStatus

    report: ScreeningReport | None = None
    error: str | None = None

    def to_summary(self) -> ScreeningSummary:
        report = (
            self.report
            if self.status in {PipelineStatus.COMPLETED, PipelineStatus.PARTIAL}
            else None
        )
        summary_type = (
            SimulatedScreeningSummary
            if report is not None
            and any(item.provenance is not None for item in report.assessments)
            else ScreeningSummary
        )
        return summary_type(
            status=self.status,
            total_findings=report.total_findings if report is not None else 0,
            assessment_statuses={a.category: a.status for a in report.assessments}
            if report is not None
            else {},
        )


def _assess_methodology(
    manuscript: ManuscriptData,
    provider: LLMProvider,
    request: ProcessingRequest,
    config: JournalConfig,
) -> CategoryAssessment:
    context = build_methodology_context(manuscript)
    envelope = build_methodology_request(context)
    response = invoke_demo_methodology(provider, envelope, request, config)
    if type(response) is not LLMAssessmentResponse:
        raise ValueError("Invalid methodology response type")
    response = LLMAssessmentResponse.model_validate(response)
    LLMOutputGuard().validate(response, envelope)
    assessed = set(response.assessed_block_ids)
    if (
        response.status
        in {AssessmentStatus.ISSUES_DETECTED, AssessmentStatus.NO_ISSUES_DETECTED}
        and not assessed
    ):
        raise ValueError("Assessment requires assessed source blocks")
    if any(
        reference.block_id not in assessed
        for finding in response.findings
        for reference in finding.source_references
    ):
        raise ValueError("Source reference is not in the assessed blocks")
    if response.findings and not assessed:
        raise ValueError("Findings require an assessed source area")

    assessment = to_category_assessment(response, context)
    assessment.summary = "Simulated assessment. " + assessment.summary
    assessment.limitations.append(
        "Fake provider returns predefined data, not scientific reasoning."
    )
    if len(assessed) < len(envelope.source_data.blocks):
        assessment.limitations.append(
            "The response identifies only a subset of supplied blocks as assessed."
        )
    return CategoryAssessment(
        **assessment.model_dump(exclude={"provenance"}),
        provenance=AssessmentProvenance(
            prompt_version=envelope.prompt_version,
            response_schema_version=envelope.response_schema_version,
            supplied_block_count=len(envelope.source_data.blocks),
            assessed_block_count=len(assessed),
        ),
    )


def _replace_methodology(
    report: ScreeningReport, assessment: CategoryAssessment
) -> ScreeningReport:
    # Construct and validate the combined report rather than using unchecked
    # model_copy(update=...). Deterministic findings remain unchanged.
    assessments = [
        assessment if item.category == AssessmentCategory.METHODOLOGY else item
        for item in report.assessments
    ]
    limitations = [
        item
        for item in report.limitations
        if item != "Only deterministic editorial checks were performed."
    ]
    limitations.append(
        "Methodology integration is an offline simulation, not scientific review."
    )
    return ScreeningReport(
        **report.model_dump(exclude={"assessments", "summary", "limitations"}),
        assessments=assessments,
        summary=(
            "Deterministic screening with optional simulated methodology. "
            f"{sum(len(item.findings) for item in assessments)} findings. "
            "Scope and statistics were not assessed."
        ),
        limitations=limitations,
    )


class ScreeningPipeline:
    """Authorized screening with opt-in offline methodology simulation."""

    def __init__(self, *, methodology_provider: LLMProvider | None = None):
        self._methodology_provider = methodology_provider

    def run(
        self,
        manuscript_path: str | Path,
        request: ProcessingRequest,
        config: JournalConfig,
    ) -> ScreeningPipelineResult:

        ingestion = SecurePipeline().run(
            manuscript_path,
            request,
            config,
        )

        if ingestion.status != PipelineStatus.COMPLETED:
            return ScreeningPipelineResult(
                ingestion=ingestion,
                status=ingestion.status,
            )

        if (
            ingestion.manuscript is None
            or ingestion.policy_decision is None
            or not ingestion.policy_decision.authorized
        ):
            return ScreeningPipelineResult(
                ingestion=ingestion,
                status=PipelineStatus.FAILED,
                error="Authorized manuscript data unavailable",
            )

        try:
            report = DeterministicScreeningEngine().run(
                ingestion.manuscript,
                config,
            )

        except Exception:
            log.error(
                "Deterministic screening failed: run_id=%s",
                ingestion.run_id,
            )

            return ScreeningPipelineResult(
                ingestion=ingestion,
                status=PipelineStatus.FAILED,
                error="Deterministic screening failed",
            )

        status = PipelineStatus.COMPLETED
        error = None
        if self._methodology_provider is not None:
            try:
                assessment = _assess_methodology(
                    ingestion.manuscript,
                    self._methodology_provider,
                    request,
                    config,
                )
                report = _replace_methodology(report, assessment)
            except Exception:
                # A failed or denied simulation must not erase valid rules output.
                log.warning(
                    "Methodology simulation failed: run_id=%s", ingestion.run_id
                )
                status = PipelineStatus.PARTIAL
                error = "Methodology simulation did not complete"
                report = _replace_methodology(
                    report,
                    CategoryAssessment(
                        category=AssessmentCategory.METHODOLOGY,
                        status=AssessmentStatus.NOT_ASSESSED,
                        summary="Methodology simulation did not complete.",
                        limitations=[error],
                    ),
                )

        try:
            report = EvidenceVerifier(ingestion.manuscript).verify_report(report)
        except Exception:
            log.error("Evidence verification failed: run_id=%s", ingestion.run_id)
            return ScreeningPipelineResult(
                ingestion=ingestion,
                status=PipelineStatus.FAILED,
                error="Evidence verification failed",
            )

        return ScreeningPipelineResult(
            ingestion=ingestion,
            status=status,
            report=report,
            error=error,
        )
