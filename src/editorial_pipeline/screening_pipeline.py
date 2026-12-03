
import logging
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

from src.editorial_pipeline.screening_models import (
    AssessmentCategory,
    AssessmentStatus,
    JournalConfig,
    ScreeningReport,
)

from src.editorial_pipeline.privacy_models import (
    ProcessingRequest,
)

from src.editorial_pipeline.secure_pipeline import (
    PipelineResult,
    PipelineStatus,
    SecurePipeline,
)

from src.editorial_pipeline.screening.deterministic_engine import (
    DeterministicScreeningEngine,
)


from src.editorial_pipeline.screening.evidence_verifier import EvidenceVerifier


log = logging.getLogger(__name__)


class ScreeningSummary(BaseModel):
    """Allowlisted aggregate output; not a manuscript report or export."""
    model_config = ConfigDict(extra="forbid", frozen=True)

    status: PipelineStatus
    total_findings: int = Field(ge=0)
    human_verification_required: bool = True
    assessment_statuses: dict[AssessmentCategory, AssessmentStatus] = Field(default_factory=dict)


class ScreeningPipelineResult(BaseModel):

    ingestion: PipelineResult
    status: PipelineStatus

    report: ScreeningReport | None = None
    error: str | None = None

    def to_summary(self) -> ScreeningSummary:
        report = self.report if self.status == PipelineStatus.COMPLETED else None
        return ScreeningSummary(
            status=self.status,
            total_findings=report.total_findings if report is not None else 0,
            assessment_statuses={
                a.category: a.status for a in report.assessments
            } if report is not None else {},
        )


class ScreeningPipeline:

    """
    Authorization-controlled deterministic screening.

    No external AI calls are performed.
    """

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
            status=PipelineStatus.COMPLETED,
            report=report,
        )
