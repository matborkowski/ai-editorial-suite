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
                "ledger_path_sha256": hashlib.sha256(
                    str(Path(self._budget.database_path).resolve()).encode("utf-8")
                ).hexdigest(),
            },
        }

    def benchmark_budget(self) -> tuple[Decimal, Decimal]:
        """Same bounds as assess(), without reserving funds."""
        return (
            self._budget.estimate_pln(
                self._input_token_bound, self._provider.max_output_tokens
            ),
            self._budget.remaining_pln,
        )

    def _settle_usage(
        self,
        reservation: BudgetReservation,
        usage: TokenUsage,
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
        except (ValueError, BudgetError):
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
    ) -> BudgetedAssessment:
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
        reservation = self._budget.reserve(
            input_tokens=self._input_token_bound,
            output_tokens=self._provider.max_output_tokens,
        )
        self._budget.begin_dispatch(reservation)

        try:
            result = OpenAIProvider.assess_with_usage(self._provider, envelope)
        except OpenAIProviderError as exc:
            if exc.usage is None:
                self._budget.mark_uncertain(reservation)
            else:
                self._settle_usage(reservation, exc.usage)
            raise
        except Exception:
            self._budget.mark_uncertain(reservation)
            raise OpenAIProviderError("External assessment failed") from None

        if result.usage is None:
            self._budget.mark_uncertain(reservation)
            raise OpenAIProviderError("Provider usage unavailable")
        cost = self._settle_usage(reservation, result.usage)
        # Billing reconciliation precedes scientific output validation.
        try:
            LLMOutputGuard().validate(result.assessment, envelope)
            validate_response_against_context(result.assessment, context)
        except ValueError:
            raise OpenAIProviderError("External assessment rejected") from None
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
