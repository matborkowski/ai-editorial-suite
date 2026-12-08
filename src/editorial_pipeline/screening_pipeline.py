import logging
from decimal import Decimal
from enum import Enum
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from src.editorial_pipeline.privacy_models import (
    ProcessingRequest,
)
from src.editorial_pipeline.screening.budget_controller import BudgetError
from src.editorial_pipeline.screening.context_builder import build_methodology_context
from src.editorial_pipeline.screening.deterministic_engine import (
    DeterministicScreeningEngine,
)
from src.editorial_pipeline.screening.evidence_verifier import EvidenceVerifier
from src.editorial_pipeline.screening.external_methodology import (
    ExternalMethodologyService,
)
from src.editorial_pipeline.screening.llm_invocation import (
    LLMInvocationDenied,
    invoke_demo_methodology,
)
from src.editorial_pipeline.screening.llm_models import (
    LLMAssessmentResponse,
    to_category_assessment,
)
from src.editorial_pipeline.screening.llm_output_guard import (
    LLMOutputGuard,
    LLMOutputRejected,
)
from src.editorial_pipeline.screening.llm_provider import LLMProvider
from src.editorial_pipeline.screening.llm_request import build_methodology_request
from src.editorial_pipeline.screening_models import (
    AssessmentCategory,
    AssessmentProvenance,
    AssessmentStatus,
    CategoryAssessment,
    JournalConfig,
    LLMProvenance,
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
    supplied_block_count: int = Field(gt=0)
    assessed_block_count: int = Field(ge=0)


class ExternalScreeningSummary(ScreeningSummary):
    """Aggregate output explicitly marked as an external methodology result."""

    methodology_llm: Literal[True] = True
    supplied_block_count: int = Field(gt=0)
    assessed_block_count: int = Field(ge=0)
    model_id: str
    input_tokens: int = Field(ge=0)
    output_tokens: int = Field(ge=0)
    estimated_cost_pln: Decimal = Field(ge=0, allow_inf_nan=False)


class MethodologyErrorCode(str, Enum):
    INVALID_CONTEXT = "invalid_context"
    AUTHORIZATION_DENIED = "authorization_denied"
    PROVIDER_FAILURE = "provider_failure"
    BUDGET_DENIED = "budget_denied"
    OUTPUT_REJECTED = "output_rejected"
    INVALID_RESPONSE = "invalid_response"
    INTEGRATION_FAILURE = "integration_failure"


class MethodologyAssessmentError(ValueError):
    def __init__(self, code: MethodologyErrorCode):
        self.code = code
        super().__init__(code.value)


class ScreeningPipelineResult(BaseModel):
    ingestion: PipelineResult
    status: PipelineStatus

    report: ScreeningReport | None = None
    error: str | None = None
    methodology_error_code: MethodologyErrorCode | None = None

    def to_summary(self) -> ScreeningSummary:
        report = (
            self.report
            if self.status in {PipelineStatus.COMPLETED, PipelineStatus.PARTIAL}
            else None
        )
        provenance = (
            next(
                (
                    item.provenance
                    for item in report.assessments
                    if item.category == AssessmentCategory.METHODOLOGY
                ),
                None,
            )
            if report is not None
            else None
        )
        values = {
            "status": self.status,
            "total_findings": report.total_findings if report is not None else 0,
            "assessment_statuses": (
                {a.category: a.status for a in report.assessments}
                if report is not None
                else {}
            ),
        }
        if isinstance(provenance, LLMProvenance):
            return ExternalScreeningSummary(
                **values,
                supplied_block_count=provenance.supplied_block_count,
                assessed_block_count=provenance.assessed_block_count,
                model_id=provenance.model_id,
                input_tokens=provenance.input_tokens,
                output_tokens=provenance.output_tokens,
                estimated_cost_pln=provenance.estimated_cost_pln,
            )
        if provenance is not None:
            return SimulatedScreeningSummary(
                **values,
                supplied_block_count=provenance.supplied_block_count,
                assessed_block_count=provenance.assessed_block_count,
            )
        return ScreeningSummary(**values)


def _assess_methodology(
    manuscript: ManuscriptData,
    provider: LLMProvider,
    request: ProcessingRequest,
    config: JournalConfig,
) -> CategoryAssessment:
    try:
        context = build_methodology_context(manuscript)
        envelope = build_methodology_request(context)
    except Exception:
        raise MethodologyAssessmentError(MethodologyErrorCode.INVALID_CONTEXT) from None

    try:
        response = invoke_demo_methodology(provider, envelope, request, config)
    except LLMInvocationDenied:
        raise MethodologyAssessmentError(
            MethodologyErrorCode.AUTHORIZATION_DENIED
        ) from None
    except Exception:
        raise MethodologyAssessmentError(
            MethodologyErrorCode.PROVIDER_FAILURE
        ) from None

    try:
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
        assessment = to_category_assessment(response, context)
    except LLMOutputRejected:
        raise MethodologyAssessmentError(MethodologyErrorCode.OUTPUT_REJECTED) from None
    except Exception:
        raise MethodologyAssessmentError(
            MethodologyErrorCode.INVALID_RESPONSE
        ) from None

    assessment.summary = "Simulated assessment. " + assessment.summary
    assessment.limitations.append(
        "Fake provider returns predefined data, not scientific reasoning."
    )
    if len(assessed) < len(envelope.source_data.blocks):
        if assessment.status == AssessmentStatus.NO_ISSUES_DETECTED:
            assessment.status = AssessmentStatus.INSUFFICIENT_INFORMATION
            assessment.summary = "Simulated assessment: incomplete source coverage."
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


def _assess_external_methodology(
    manuscript: ManuscriptData,
    service: ExternalMethodologyService,
    request: ProcessingRequest,
    config: JournalConfig,
) -> CategoryAssessment:
    try:
        context = build_methodology_context(manuscript)
        envelope = build_methodology_request(context)
    except Exception:
        raise MethodologyAssessmentError(MethodologyErrorCode.INVALID_CONTEXT) from None

    try:
        result = service.assess(context, request, config)
    except LLMInvocationDenied:
        raise MethodologyAssessmentError(
            MethodologyErrorCode.AUTHORIZATION_DENIED
        ) from None
    except BudgetError:
        raise MethodologyAssessmentError(MethodologyErrorCode.BUDGET_DENIED) from None
    except Exception:
        raise MethodologyAssessmentError(
            MethodologyErrorCode.PROVIDER_FAILURE
        ) from None

    try:
        response = LLMAssessmentResponse.model_validate(result.assessment)
        LLMOutputGuard().validate(response, envelope)
        assessed = set(response.assessed_block_ids)
        if (
            response.status
            in {AssessmentStatus.ISSUES_DETECTED, AssessmentStatus.NO_ISSUES_DETECTED}
            and not assessed
        ):
            raise ValueError("Assessment requires assessed source blocks")
        assessment = to_category_assessment(response, context)
        assessment.summary = "LLM assessment. " + assessment.summary
        assessment.limitations.append(
            "External LLM assessment requires independent human verification."
        )
        if len(assessed) < len(envelope.source_data.blocks):
            if assessment.status == AssessmentStatus.NO_ISSUES_DETECTED:
                assessment.status = AssessmentStatus.INSUFFICIENT_INFORMATION
                assessment.summary = "LLM assessment: incomplete source coverage."
            assessment.limitations.append(
                "The response identifies only a subset of supplied blocks as assessed."
            )
        return CategoryAssessment(
            **assessment.model_dump(exclude={"provenance"}),
            provenance=LLMProvenance(
                model_id=result.execution.requested_model_id,
                prompt_version=envelope.prompt_version,
                response_schema_version=envelope.response_schema_version,
                supplied_block_count=len(envelope.source_data.blocks),
                assessed_block_count=len(assessed),
                input_tokens=result.input_tokens,
                output_tokens=result.output_tokens,
                estimated_cost_pln=result.estimated_cost_pln,
                execution=result.execution,
            ),
        )
    except LLMOutputRejected:
        raise MethodologyAssessmentError(MethodologyErrorCode.OUTPUT_REJECTED) from None
    except Exception:
        raise MethodologyAssessmentError(
            MethodologyErrorCode.INVALID_RESPONSE
        ) from None


def _replace_methodology(
    report: ScreeningReport, assessment: CategoryAssessment, *, external: bool = False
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
    if external:
        limitations.append(
            "External methodology assessment is experimental and requires human review."
        )
    else:
        limitations.append(
            "Methodology integration is an offline simulation, not scientific review."
        )
    return ScreeningReport(
        **report.model_dump(exclude={"assessments", "summary", "limitations"}),
        assessments=assessments,
        summary=(
            (
                "Deterministic screening with optional external LLM methodology. "
                if external
                else "Deterministic screening with optional simulated methodology. "
            )
            + f"{sum(len(item.findings) for item in assessments)} findings. "
            "Scope and statistics were not assessed."
        ),
        limitations=limitations,
    )


class ScreeningPipeline:
    """Authorized screening with explicit opt-in methodology services."""

    def __init__(
        self,
        *,
        methodology_provider: LLMProvider | None = None,
        external_methodology_service: ExternalMethodologyService | None = None,
    ):
        if (
            methodology_provider is not None
            and external_methodology_service is not None
        ):
            raise ValueError("Select exactly one methodology mode")
        if (
            external_methodology_service is not None
            and type(external_methodology_service) is not ExternalMethodologyService
        ):
            raise ValueError("Unapproved external methodology service")
        self._methodology_provider = methodology_provider
        self._external_methodology_service = external_methodology_service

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
        methodology_error_code = None
        external = self._external_methodology_service is not None
        mode_label = "external LLM" if external else "simulation"
        if self._methodology_provider is not None or external:
            try:
                if external:
                    assessment = _assess_external_methodology(
                        ingestion.manuscript,
                        self._external_methodology_service,
                        request,
                        config,
                    )
                else:
                    assessment = _assess_methodology(
                        ingestion.manuscript,
                        self._methodology_provider,
                        request,
                        config,
                    )
                report = _replace_methodology(report, assessment, external=external)
            except Exception as exc:
                methodology_error_code = (
                    exc.code
                    if isinstance(exc, MethodologyAssessmentError)
                    else MethodologyErrorCode.INTEGRATION_FAILURE
                )
                # A failed or denied simulation must not erase valid rules output.
                log.warning(
                    "Methodology %s failed: run_id=%s code=%s",
                    mode_label,
                    ingestion.run_id,
                    methodology_error_code.value,
                )
                status = PipelineStatus.PARTIAL
                error = f"Methodology {mode_label} did not complete"
                report = _replace_methodology(
                    report,
                    CategoryAssessment(
                        category=AssessmentCategory.METHODOLOGY,
                        status=AssessmentStatus.NOT_ASSESSED,
                        summary=f"{error}.",
                        limitations=[error, methodology_error_code.value],
                    ),
                    external=external,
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
            methodology_error_code=methodology_error_code,
        )
