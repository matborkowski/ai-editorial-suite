"""Provider-neutral LLM interface and a network-free fake implementation."""

from typing import Protocol, runtime_checkable

from src.editorial_pipeline.screening.llm_models import LLMAssessmentResponse
from src.editorial_pipeline.screening.llm_request import MethodologyRequest


@runtime_checkable
class LLMProvider(Protocol):
    """Minimal interface required by an assessment engine."""

    provider_id: str

    def assess_methodology(
        self,
        request: MethodologyRequest,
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
        self.last_request: MethodologyRequest | None = None

    def assess_methodology(
        self,
        request: MethodologyRequest,
    ) -> LLMAssessmentResponse:
        self.call_count += 1
        self.last_request = request
        return self._response.model_copy(deep=True)
