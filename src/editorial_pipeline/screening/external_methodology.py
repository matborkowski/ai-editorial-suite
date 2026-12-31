"""Budgeted external methodology invocation, restricted to synthetic MVP data.

Construct this service only from trusted deployment configuration. It is not
a sandbox, and does not authenticate the origin of declared synthetic data.
"""

import hashlib
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

from pydantic import ValidationError

from src.editorial_pipeline.privacy_models import (
    DataClassification,
    ProcessingRequest,
)
from src.editorial_pipeline.screening.budget_controller import (
    BudgetController,
    BudgetError,
    BudgetOverrun,
    BudgetReservation,
)
from src.editorial_pipeline.screening.context_builder import AssessmentContext
from src.editorial_pipeline.screening.llm_invocation import LLMInvocationDenied
from src.editorial_pipeline.screening.llm_models import (
    LLMAssessmentResponse,
    validate_response_against_context,
)
from src.editorial_pipeline.screening.llm_output_guard import LLMOutputGuard
from src.editorial_pipeline.screening.llm_provider_openai import (
    OpenAIProvider,
    OpenAIProviderError,
    TokenUsage,
)
from src.editorial_pipeline.screening.llm_request import build_methodology_request
from src.editorial_pipeline.screening.provider_registry import (
    ProviderApprovalDenied,
    ProviderRegistry,
    authorize_external_provider,
)
from src.editorial_pipeline.screening_models import APIExecutionMetadata, JournalConfig


@dataclass(frozen=True)
class BudgetedAssessment:
    assessment: LLMAssessmentResponse
    input_tokens: int
    output_tokens: int
    estimated_cost_pln: Decimal
    execution: APIExecutionMetadata
    cached_tokens: int | None = None
    cache_write_tokens: int | None = None
    reasoning_tokens: int | None = None


@dataclass
class BenchmarkAttempt:
    """Allowlisted evidence only. Never include request or rejected output text."""

    key: tuple[str, str, int] | None = None
    reservation_id: str | None = None
    phase: str = "not_sent"
    failure: str = "pre_dispatch"
    cost: Decimal | None = None
    schema_valid: bool | None = None
    source_locations_valid: bool | None = None
    assessment_status: str | None = None


class ExternalMethodologyService:
    """Explicit, synthetic-only integration; not connected to the UI."""

    def __init__(
        self,
        *,
        provider: OpenAIProvider,
        registry: ProviderRegistry,
        budget: BudgetController,
        input_token_bound: int,
    ):
        if type(provider) is not OpenAIProvider:
            raise LLMInvocationDenied("Unapproved adapter implementation")
        if type(input_token_bound) is not int or input_token_bound < 1:
            raise ValueError("Positive input token bound required")
        self._provider = provider
        self._registry = ProviderRegistry.model_validate(registry)
        self._budget = budget
        self._input_token_bound = input_token_bound

    @property
    def model_id(self) -> str:
        return self._provider.model_id

    def experiment_settings(self) -> dict:
        """Configuration snapshot; excludes credentials and raw source data."""
        config = self._budget.config
        return {
            "provider": self._provider.experiment_settings(),
            "input_token_bound": self._input_token_bound,
            "budget": {
                "limit_pln": str(config.limit_pln),
                "usd_to_pln": str(config.usd_to_pln),
                "input_usd_per_million": str(config.price.input_usd_per_million),
                "output_usd_per_million": str(config.price.output_usd_per_million),
                "cached_input_usd_per_million": (
                    str(config.price.cached_input_usd_per_million)
                    if config.price.cached_input_usd_per_million is not None
                    else None
                ),
                "cache_write_usd_per_million": (
                    str(config.price.cache_write_usd_per_million)
                    if config.price.cache_write_usd_per_million is not None
                    else None
                ),
                "reserve_output_tokens": config.reserve_output_tokens,
                "ledger_id": self._budget.ledger_id,
                "ledger_path_sha256": hashlib.sha256(
                    str(Path(self._budget.database_path).resolve()).encode("utf-8")
                ).hexdigest(),
            },
        }

    def benchmark_budget(self) -> tuple[Decimal, Decimal]:
        """Same bounds as assess(), without reserving funds."""
        unit, remaining, _ = self.benchmark_availability()
        return unit, remaining

    def benchmark_availability(self) -> tuple[Decimal, Decimal, bool]:
        remaining, blocked = self._budget.availability()
        unit = self._budget.estimate_pln(
            self._input_token_bound, self._provider.max_output_tokens
        )
        return unit, remaining, blocked

    def verify_benchmark_history(self, pin: str, records: list[dict]) -> None:
        self._budget.verify_attempts(
            pin,
            {
                (r["case_id"], r["run"]): (r["reservation_id"], r["estimated_cost_pln"])
                for r in records
            },
        )

    def _settle_usage(
        self,
        reservation: BudgetReservation,
        usage: TokenUsage,
        trace: BenchmarkAttempt,
    ) -> Decimal:
        try:
            return self._budget.settle(
                reservation,
                input_tokens=usage.input_tokens,
                output_tokens=usage.output_tokens,
                cached_tokens=usage.cached_tokens,
                cache_write_tokens=usage.cache_write_tokens,
                reasoning_tokens=usage.reasoning_tokens,
            )
        except BudgetOverrun as exc:
            trace.cost = exc.actual_pln
            trace.failure = "reconciliation_required"
            raise
        except (ValueError, BudgetError):
            trace.failure = "reconciliation_required"
            try:
                self._budget.mark_uncertain(reservation)
            except BudgetError:
                # The reservation may already be settled,
                # including a recorded budget overrun.
                pass

            raise BudgetError("API cost reconciliation required") from None

    def assess(
        self,
        context: AssessmentContext,
        processing_request: ProcessingRequest,
        config: JournalConfig,
        *,
        attempt: BenchmarkAttempt | None = None,
    ) -> BudgetedAssessment:
        trace = attempt if attempt is not None else BenchmarkAttempt()
        try:
            request = ProcessingRequest.model_validate(processing_request)
            if (
                request.classification != DataClassification.SYNTHETIC
                or not request.processing_authorized
            ):
                raise LLMInvocationDenied("Only explicitly authorized synthetic data")
            authorize_external_provider(
                processing_request=request,
                journal_config=config,
                registry=self._registry,
                provider_id="openai",
                model_id=self._provider.model_id,
            )
            envelope = build_methodology_request(context)
        except (ValidationError, ProviderApprovalDenied, ValueError):
            raise LLMInvocationDenied(
                "External methodology authorization denied"
            ) from None

        # Conservative byte-based estimate including the response schema and
        # framing allowance. Not a certified model-specific token count.
        size = (
            len(envelope.source_data.model_dump_json().encode("utf-8"))
            + len(envelope.system_prompt.encode("utf-8"))
            + len(str(LLMAssessmentResponse.model_json_schema()).encode("utf-8"))
            + 2048
        )
        if size > self._input_token_bound:
            raise LLMInvocationDenied("Input exceeds configured reservation bound")
        trace.failure = "client_preflight"
        self._provider.preflight(envelope)
        trace.failure = "budget_denied"
        reservation = self._budget.reserve(
            input_tokens=self._input_token_bound,
            output_tokens=self._provider.max_output_tokens,
            attempt=trace.key,
        )
        trace.reservation_id = reservation.reservation_id
        self._budget.begin_dispatch(reservation)
        trace.phase = "dispatch_unknown"
        trace.failure = "provider_error"

        try:
            result = OpenAIProvider.assess_with_usage(self._provider, envelope)
        except OpenAIProviderError as exc:
            trace.failure = exc.category
            if exc.invalid_schema:
                trace.schema_valid = False
                trace.failure = "invalid_schema"
                trace.phase = "response_received"
            if exc.usage is None:
                self._budget.mark_uncertain(reservation)
            else:
                trace.phase = "response_received"
                trace.cost = self._settle_usage(reservation, exc.usage, trace)
            raise
        except Exception:
            self._budget.mark_uncertain(reservation)
            raise OpenAIProviderError("External assessment failed") from None

        trace.phase = "response_received"
        trace.schema_valid = True
        trace.failure = "usage_unavailable"
        if result.usage is None:
            self._budget.mark_uncertain(reservation)
            raise OpenAIProviderError("Provider usage unavailable")
        trace.failure = "reconciliation_required"
        cost = self._settle_usage(reservation, result.usage, trace)
        trace.cost = cost
        trace.assessment_status = result.assessment.status.value
        # Billing reconciliation precedes scientific output validation.
        try:
            LLMOutputGuard().validate(result.assessment, envelope)
        except ValueError:
            trace.failure = "output_guard"
            raise OpenAIProviderError("External assessment rejected") from None
        try:
            validate_response_against_context(result.assessment, context)
        except ValueError:
            trace.failure = "invalid_source"
            trace.source_locations_valid = False
            raise OpenAIProviderError("External assessment rejected") from None
        trace.source_locations_valid = True
        return BudgetedAssessment(
            assessment=result.assessment,
            input_tokens=result.usage.input_tokens,
            output_tokens=result.usage.output_tokens,
            estimated_cost_pln=cost,
            execution=result.execution,
            cached_tokens=result.usage.cached_tokens,
            cache_write_tokens=result.usage.cache_write_tokens,
            reasoning_tokens=result.usage.reasoning_tokens,
        )
