from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest

from src.editorial_pipeline.screening.context_builder import AssessmentContext
from src.editorial_pipeline.screening.llm_models import LLMAssessmentResponse
from src.editorial_pipeline.screening.llm_provider_openai import (
    OpenAIProvider,
    OpenAIProviderError,
    TokenUsage,
)
from src.editorial_pipeline.screening.llm_request import (
    build_methodology_request,
)
from src.editorial_pipeline.screening_models import (
    AssessmentStatus,
    BlockType,
    TextBlock,
)
from tests.sdk_stub import install_raw_response


class FakeResponses:
    def __init__(self, response=None, error=None):
        self.response = response
        self.error = error
        self.calls = []

    def parse(self, **kwargs):
        self.calls.append(kwargs)
        if self.error:
            raise self.error
        return self.response


class FakeClient:
    def __init__(self, responses):
        self.responses = responses
        install_raw_response(responses)


@pytest.fixture
def request_envelope():
    return build_methodology_request(
        AssessmentContext(
            assessment="methodology",
            manuscript_id="SYNTHETIC-001",
            blocks=(
                TextBlock(
                    block_id="B1",
                    section="methods",
                    block_type=BlockType.PARAGRAPH,
                    text="Synthetic analytical procedure.",
                ),
            ),
        )
    )


def test_provider_uses_responses_parse_and_pydantic_schema(request_envelope):
    expected = LLMAssessmentResponse(
        status=AssessmentStatus.NO_ISSUES_DETECTED,
        assessed_block_ids=("B1",),
    )
    responses = FakeResponses(
        SimpleNamespace(status="completed", output_parsed=expected)
    )
    provider = OpenAIProvider(
        model_id="test-model",
        client=FakeClient(responses),
    )

    result = provider.assess_methodology(request_envelope)

    assert result == expected
    call = responses.calls[0]
    assert call["model"] == "test-model"
    assert call["text_format"] is LLMAssessmentResponse
    assert call["store"] is False
    assert call["service_tier"] == "default"
    assert call["max_output_tokens"] == 4096
    assert call["input"][0]["role"] == "system"
    assert call["input"][1]["role"] == "user"
    assert "Synthetic analytical procedure." in call["input"][1]["content"]


def test_model_id_must_be_explicit():
    with pytest.raises(ValueError):
        OpenAIProvider(model_id=" ", client=FakeClient(FakeResponses()))


def test_non_completed_response_is_rejected(request_envelope):
    provider = OpenAIProvider(
        model_id="test-model",
        client=FakeClient(
            FakeResponses(SimpleNamespace(status="incomplete", output_parsed=None))
        ),
    )
    with pytest.raises(OpenAIProviderError, match="not completed"):
        provider.assess_methodology(request_envelope)


def test_missing_parsed_output_is_rejected(request_envelope):
    provider = OpenAIProvider(
        model_id="test-model",
        client=FakeClient(
            FakeResponses(SimpleNamespace(status="completed", output_parsed=None))
        ),
    )
    with pytest.raises(OpenAIProviderError, match="no structured"):
        provider.assess_methodology(request_envelope)


def test_provider_error_is_sanitized(request_envelope):
    class SecretError(Exception):
        pass

    provider = OpenAIProvider(
        model_id="test-model",
        client=FakeClient(FakeResponses(error=SecretError("secret manuscript text"))),
    )
    with pytest.raises(OpenAIProviderError) as exc:
        provider.assess_methodology(request_envelope)
    assert "secret manuscript text" not in str(exc.value)


def test_request_validation_happens_before_dispatch(request_envelope):
    invalid = request_envelope.model_copy(update={"prompt_version": "attacker"})
    responses = FakeResponses()
    provider = OpenAIProvider(model_id="test-model", client=FakeClient(responses))
    with pytest.raises(OpenAIProviderError, match="Invalid methodology request"):
        provider.assess_methodology(invalid)
    assert responses.calls == []


def test_invalid_configuration_is_rejected():
    with pytest.raises(ValueError):
        OpenAIProvider(model_id="test-model", timeout_seconds=0)
    with pytest.raises(ValueError):
        OpenAIProvider(model_id="test-model", max_output_tokens=0)
    with pytest.raises(ValueError):
        OpenAIProvider(model_id="test-model", reasoning_effort="extreme")


def test_reasoning_effort_can_be_disabled(request_envelope):
    expected = LLMAssessmentResponse(
        status=AssessmentStatus.NO_ISSUES_DETECTED,
        assessed_block_ids=("B1",),
    )
    responses = FakeResponses(
        SimpleNamespace(status="completed", output_parsed=expected)
    )
    provider = OpenAIProvider(
        model_id="test-model",
        client=FakeClient(responses),
        reasoning_effort=None,
    )
    provider.assess_methodology(request_envelope)
    assert "reasoning" not in responses.calls[0]


def test_execution_metadata_distinguishes_requested_and_reported(request_envelope):
    response = SimpleNamespace(
        status="completed",
        output_parsed=LLMAssessmentResponse(
            status=AssessmentStatus.NO_ISSUES_DETECTED,
            assessed_block_ids=("B1",),
        ),
        model="test-model-snapshot",
        id="resp_test",
        service_tier="default",
    )
    provider = OpenAIProvider(
        model_id="test-model", client=FakeClient(FakeResponses(response))
    )
    metadata = provider.assess_with_usage(request_envelope).execution
    assert metadata.requested_model_id == "test-model"
    assert metadata.resolved_model_id == "test-model-snapshot"
    assert metadata.response_id == "resp_test"
    assert metadata.reported_service_tier == "default"
    assert metadata.requested_service_tier == "default"
    assert metadata.reasoning_effort == "medium"
    assert metadata.max_output_tokens == 4096
    assert metadata.store is False
    assert metadata.prompt_version == request_envelope.prompt_version
    assert metadata.response_schema_version == request_envelope.response_schema_version
    assert datetime.fromisoformat(metadata.completed_at_utc).utcoffset() == timedelta(0)


@pytest.mark.parametrize("value", [None, "", "private source text", "x" * 129, 123])
def test_unavailable_or_invalid_metadata_is_not_invented(request_envelope, value):
    response = SimpleNamespace(
        status="completed",
        output_parsed=LLMAssessmentResponse(
            status=AssessmentStatus.NO_ISSUES_DETECTED,
            assessed_block_ids=("B1",),
        ),
        model=value,
        id=value,
        service_tier=value,
    )
    provider = OpenAIProvider(
        model_id="test-model", client=FakeClient(FakeResponses(response))
    )
    metadata = provider.assess_with_usage(request_envelope).execution
    assert metadata.resolved_model_id is None
    assert metadata.response_id is None
    assert metadata.reported_service_tier is None


def test_token_usage_accepts_complete_details():
    usage = TokenUsage(
        input_tokens=2000,
        output_tokens=600,
        cached_tokens=500,
        cache_write_tokens=1000,
        reasoning_tokens=300,
    )

    assert usage.input_tokens == 2000
    assert usage.output_tokens == 600
    assert usage.cached_tokens == 500
    assert usage.cache_write_tokens == 1000
    assert usage.reasoning_tokens == 300


def test_token_usage_preserves_backward_compatibility():
    usage = TokenUsage(1000, 500)

    assert usage.cached_tokens is None
    assert usage.cache_write_tokens is None
    assert usage.reasoning_tokens is None


def test_token_usage_distinguishes_zero_from_missing():
    usage = TokenUsage(
        1000,
        500,
        cached_tokens=0,
        cache_write_tokens=0,
        reasoning_tokens=0,
    )

    assert usage.cached_tokens == 0
    assert usage.cache_write_tokens == 0
    assert usage.reasoning_tokens == 0


@pytest.mark.parametrize(
    "field",
    [
        "input_tokens",
        "output_tokens",
        "cached_tokens",
        "cache_write_tokens",
        "reasoning_tokens",
    ],
)
@pytest.mark.parametrize("value", [-1, True, 1.5, "10"])
def test_token_usage_rejects_invalid_values(field, value):
    values = {
        "input_tokens": 1000,
        "output_tokens": 500,
    }
    values[field] = value

    with pytest.raises(ValueError):
        TokenUsage(**values)


def test_token_usage_rejects_excessive_cache_tokens():
    with pytest.raises(ValueError, match="Cache tokens"):
        TokenUsage(
            1000,
            500,
            cached_tokens=600,
            cache_write_tokens=500,
        )


def test_token_usage_rejects_excessive_reasoning_tokens():
    with pytest.raises(ValueError, match="Reasoning tokens"):
        TokenUsage(1000, 500, reasoning_tokens=501)


@pytest.mark.parametrize(
    "status",
    ["completed", "incomplete"],
)
def test_provider_extracts_detailed_usage(request_envelope, status):
    response = SimpleNamespace(
        status=status,
        output_parsed=LLMAssessmentResponse(
            status=AssessmentStatus.NO_ISSUES_DETECTED,
            assessed_block_ids=("B1",),
        ),
        usage=SimpleNamespace(
            input_tokens=2000,
            output_tokens=600,
            input_tokens_details=SimpleNamespace(
                cached_tokens=500,
                cache_write_tokens=1000,
            ),
            output_tokens_details=SimpleNamespace(
                reasoning_tokens=300,
            ),
        ),
    )

    provider = OpenAIProvider(
        model_id="test-model",
        client=FakeClient(FakeResponses(response)),
    )

    if status == "completed":
        usage = provider.assess_with_usage(request_envelope).usage
    else:
        with pytest.raises(OpenAIProviderError) as exc:
            provider.assess_with_usage(request_envelope)

        usage = exc.value.usage

    assert usage == TokenUsage(
        2000,
        600,
        cached_tokens=500,
        cache_write_tokens=1000,
        reasoning_tokens=300,
    )


def test_provider_handles_missing_usage_details(
    request_envelope,
):
    response = SimpleNamespace(
        status="completed",
        output_parsed=LLMAssessmentResponse(
            status=AssessmentStatus.NO_ISSUES_DETECTED,
            assessed_block_ids=("B1",),
        ),
        usage=SimpleNamespace(
            input_tokens=1000,
            output_tokens=500,
        ),
    )

    provider = OpenAIProvider(
        model_id="test-model",
        client=FakeClient(FakeResponses(response)),
    )

    result = provider.assess_with_usage(request_envelope)

    assert result.usage == TokenUsage(1000, 500)


def test_missing_deferred_parse_stops_at_preflight(request_envelope):
    client = FakeClient(FakeResponses())
    del client.responses.with_raw_response
    provider = OpenAIProvider(model_id="test-model", client=client)
    with pytest.raises(OpenAIProviderError, match="Incompatible"):
        provider.preflight(request_envelope)
    assert client.responses.calls == []


@pytest.mark.parametrize("decoder_error", [True, False])
def test_local_decoder_failure_preserves_only_usage(request_envelope, decoder_error):
    client = FakeClient(
        FakeResponses(
            SimpleNamespace(
                status="completed",
                usage=SimpleNamespace(input_tokens=8, output_tokens=4),
            )
        )
    )
    dispatch = client.responses.with_raw_response.parse

    def decode():
        if decoder_error:
            raise RuntimeError("PRIVATE_REJECTED_TEXT")
        return SimpleNamespace(
            status="incomplete", output_parsed="PRIVATE_REJECTED_TEXT"
        )

    def get_response(**options):
        raw = dispatch(**options)
        raw.parse = decode
        return raw

    client.responses.with_raw_response.parse = get_response
    provider = OpenAIProvider(model_id="test-model", client=client)
    with pytest.raises(OpenAIProviderError) as error:
        provider.assess_with_usage(request_envelope)
    assert len(client.responses.calls) == 1
    assert error.value.usage == TokenUsage(8, 4)
    assert not error.value.invalid_schema
    assert "PRIVATE_REJECTED_TEXT" not in str(error.value)
