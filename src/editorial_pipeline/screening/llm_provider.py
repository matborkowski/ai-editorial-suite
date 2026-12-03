"""Provider-neutral LLM interface and a network-free fake implementation."""

from typing import Protocol, runtime_checkable

from src.editorial_pipeline.screening.context_builder import AssessmentContext
from src.editorial_pipeline.screening.llm_models import LLMAssessmentResponse


@runtime_checkable
class LLMProvider(Protocol):
    """Minimal interface required by an assessment engine."""

    provider_id: str

    def assess_methodology(
        self,
        context: AssessmentContext,
    ) -> LLMAssessmentResponse:
        """Return structured methodology assessment output."""
        ...


class FakeLLMProvider:
    """Deterministic provider substitute for tests and offline demos.

    This class performs no network access and does not inspect manuscript
    content. The response is supplied explicitly by the test or caller.
    """

    provider_id = "fake"

    def __init__(self, response: LLMAssessmentResponse):
        self._response = response
        self.call_count = 0
        self.last_context: AssessmentContext | None = None

    def assess_methodology(
        self,
        context: AssessmentContext,
    ) -> LLMAssessmentResponse:
        self.call_count += 1
        self.last_context = context
        return self._response.model_copy(deep=True)
