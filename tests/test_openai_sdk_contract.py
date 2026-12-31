"""Exercise the installed SDK, including request serialization, without network I/O."""

import json

import httpx
import pytest
from openai import OpenAI

from scientific_benchmark.benchmark_runner import to_context
from src.editorial_pipeline.screening.llm_provider_openai import (
    OpenAIProvider,
    OpenAIProviderError,
)
from src.editorial_pipeline.screening.llm_request import build_methodology_request


@pytest.fixture
def envelope():
    return build_methodology_request(
        to_context(
            {
                "case_id": "demo",
                "blocks": [
                    {
                        "block_id": "b1",
                        "section": "methods",
                        "text": "Synthetic example.",
                    }
                ],
            }
        )
    )


def sdk_client(handler, **changes):
    options = dict(
        api_key="offline-test",
        base_url="https://api.openai.com/v1",
        timeout=120.0,
        max_retries=0,
        http_client=httpx.Client(
            transport=httpx.MockTransport(handler), trust_env=False
        ),
    )
    return OpenAI(**(options | changes))


@pytest.mark.parametrize("written", [None, 0, 6])
def test_sdk_request_and_response_offline(envelope, written):
    details = {"cached_tokens": 2}
    if written is not None:
        details["cache_write_tokens"] = written
    requests = []

    def respond(request):
        requests.append(request)
        return httpx.Response(
            200,
            json={
                "id": "resp_mock",
                "object": "response",
                "model": "offline",
                "status": "completed",
                "output": [
                    {
                        "id": "msg_mock",
                        "type": "message",
                        "role": "assistant",
                        "status": "completed",
                        "content": [
                            {
                                "type": "output_text",
                                "annotations": [],
                                "text": json.dumps(
                                    {
                                        "status": "no_issues_detected",
                                        "assessed_block_ids": ["b1"],
                                        "summary": "",
                                        "findings": [],
                                        "limitations": [],
                                    }
                                ),
                            }
                        ],
                    }
                ],
                "usage": {
                    "input_tokens": 9,
                    "input_tokens_details": details,
                    "output_tokens": 4,
                    "total_tokens": 13,
                },
            },
        )

    with sdk_client(respond) as client:
        provider = OpenAIProvider(model_id="offline", client=client)
        provider.preflight(envelope)
        assert not requests
        result = provider.assess_with_usage(envelope)
    assert len(requests) == 1
    assert requests[0].url.path == "/v1/responses"
    payload = json.loads(requests[0].content)
    assert payload["prompt_cache_options"] == {"mode": "implicit", "ttl": "30m"}
    assert payload["text"]["format"]["strict"] is True
    assert payload["store"] is False
    assert result.assessment.assessed_block_ids == ("b1",)
    assert result.usage.input_tokens == 9
    assert result.usage.cached_tokens == 2
    assert result.usage.cache_write_tokens == written


@pytest.mark.parametrize(
    "changes",
    [
        {"timeout": None},
        {"timeout": 300},
        {"max_retries": 1},
        {"base_url": "https://example.invalid/v1"},
    ],
)
def test_unexpected_sdk_configuration(envelope, changes):
    with sdk_client(lambda _: pytest.fail("No request expected"), **changes) as client:
        provider = OpenAIProvider(model_id="offline", client=client)
        with pytest.raises(OpenAIProviderError, match="configuration"):
            provider.preflight(envelope)


@pytest.mark.parametrize("timeout", [float("inf"), float("nan"), True, -1, 0])
def test_timeout_must_be_finite_positive(timeout):
    with pytest.raises(ValueError, match="timeout"):
        OpenAIProvider(model_id="offline", client=object(), timeout_seconds=timeout)


def test_cr44_default_transport_is_isolated_and_owned(monkeypatch, envelope):
    # No HTTP call. Ignore proxy configuration even during SDK construction.
    monkeypatch.setenv("OPENAI_API_KEY", "offline-test")
    monkeypatch.setenv("HTTPS_PROXY", "unsupported://proxy.invalid")
    with OpenAIProvider(model_id="offline") as provider:
        provider.preflight(envelope)
        transport = provider._client._client
        assert transport.trust_env is False
        assert transport.follow_redirects is False
        assert not transport.is_closed
    assert transport.is_closed


def test_cr44_injected_transport_remains_caller_owned(envelope):
    with sdk_client(lambda _: pytest.fail("No request expected")) as client:
        with OpenAIProvider(model_id="offline", client=client) as provider:
            provider.preflight(envelope)
        assert not client.is_closed()
    with pytest.raises(OpenAIProviderError, match="configuration"):
        provider.preflight(envelope)


def test_cr44_sdk_initialization_failure_closes_http_client(monkeypatch):
    captured = []

    def fail(**options):
        captured.append(options["http_client"])
        raise ValueError("private error")

    monkeypatch.setattr(
        "src.editorial_pipeline.screening.llm_provider_openai.OpenAI", fail
    )
    with pytest.raises(OpenAIProviderError, match="initialization") as error:
        OpenAIProvider(model_id="offline")
    assert captured[0].is_closed
    assert "private error" not in str(error.value)


@pytest.mark.parametrize(
    "usage",
    [
        '{"input_tokens":2,"input_tokens":5,"output_tokens":4}',
        '{"input_tokens":2,"output_tokens":4,"total_tokens":6.0}',
        '{"input_tokens":"2","output_tokens":4}',
        '{"input_tokens":true,"output_tokens":4}',
        '{"input_tokens":2,"output_tokens":4,"input_tokens_details":[]}',
        '{"input_tokens":2,"output_tokens":4,"output_tokens_details":"unknown"}',
    ],
)
def test_ambiguous_raw_counters_are_never_coerced(envelope, usage):
    body = '{"object":"response","status":"incomplete","usage":' + usage + "}"
    with sdk_client(lambda _: httpx.Response(200, content=body)) as client:
        with pytest.raises(OpenAIProviderError) as error:
            OpenAIProvider(model_id="offline", client=client).assess_with_usage(
                envelope
            )
    assert error.value.usage is None


@pytest.mark.parametrize(
    "body",
    [
        '{"object":"response","status":"completed","usage":USAGE,"output":',
        '{"object":"other","status":"completed","usage":USAGE}',
        '{"object":"response","status":"in_progress","usage":USAGE}',
    ],
)
def test_no_settlement_from_partial_or_unexpected_envelopes(envelope, body):
    body = body.replace("USAGE", '{"input_tokens":2,"output_tokens":4}')
    with sdk_client(lambda _: httpx.Response(200, content=body)) as client:
        with pytest.raises(OpenAIProviderError) as error:
            OpenAIProvider(model_id="offline", client=client).assess_with_usage(
                envelope
            )
    assert error.value.usage is None
