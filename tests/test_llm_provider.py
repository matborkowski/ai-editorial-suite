from src.editorial_pipeline.screening.context_builder import AssessmentContext
from src.editorial_pipeline.screening.llm_models import LLMAssessmentResponse
from src.editorial_pipeline.screening.llm_provider import (
    FakeLLMProvider,
    LLMProvider,
)
from src.editorial_pipeline.screening_models import AssessmentStatus


def test_fake_provider_implements_provider_protocol():
    response = LLMAssessmentResponse(
        status=AssessmentStatus.NO_ISSUES_DETECTED,
        summary="No potential methodology issues identified.",
    )
    provider = FakeLLMProvider(response)

    assert isinstance(provider, LLMProvider)


def test_fake_provider_returns_copy_without_network_access():
    response = LLMAssessmentResponse(
        status=AssessmentStatus.NO_ISSUES_DETECTED,
        summary="Synthetic response.",
    )
    provider = FakeLLMProvider(response)
    context = AssessmentContext(
        assessment="methodology",
        manuscript_id="MS-SYNTHETIC",
    )

    result = provider.assess_methodology(context)

    assert result == response
    assert result is not response
    assert provider.call_count == 1
    assert provider.last_context is context
    assert provider.provider_id == "fake"


def test_fake_provider_returns_independent_response_each_time():
    response = LLMAssessmentResponse(
        status=AssessmentStatus.NO_ISSUES_DETECTED,
    )
    provider = FakeLLMProvider(response)
    context = AssessmentContext(
        assessment="methodology",
        manuscript_id="MS-SYNTHETIC",
    )

    first = provider.assess_methodology(context)
    second = provider.assess_methodology(context)

    assert first is not second
    assert provider.call_count == 2
