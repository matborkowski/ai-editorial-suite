from src.editorial_pipeline.screening.context_builder import AssessmentContext
from src.editorial_pipeline.screening.llm_models import LLMAssessmentResponse
from src.editorial_pipeline.screening.llm_provider import (
    FakeLLMProvider,
    LLMProvider,
)
from src.editorial_pipeline.screening.llm_request import build_methodology_request
from src.editorial_pipeline.screening_models import (
    AssessmentStatus,
    BlockType,
    TextBlock,
)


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
    request = build_methodology_request(
        AssessmentContext(
            assessment="methodology",
            manuscript_id="MS-SYNTHETIC",
            blocks=(
                TextBlock(
                    block_id="B1",
                    section="methods",
                    block_type=BlockType.PARAGRAPH,
                    text="Synthetic methods.",
                ),
            ),
        )
    )

    result = provider.assess_methodology(request)

    assert result == response
    assert result is not response
    assert provider.call_count == 1
    assert provider.last_request is request
    assert provider.provider_id == "fake"


def test_fake_provider_returns_independent_response_each_time():
    response = LLMAssessmentResponse(
        status=AssessmentStatus.NO_ISSUES_DETECTED,
    )
    provider = FakeLLMProvider(response)
    request = build_methodology_request(
        AssessmentContext(
            assessment="methodology",
            manuscript_id="MS-SYNTHETIC",
            blocks=(
                TextBlock(
                    block_id="B1",
                    section="methods",
                    block_type=BlockType.PARAGRAPH,
                    text="Synthetic methods.",
                ),
            ),
        )
    )

    first = provider.assess_methodology(request)
    second = provider.assess_methodology(request)

    assert first is not second
    assert provider.call_count == 2
