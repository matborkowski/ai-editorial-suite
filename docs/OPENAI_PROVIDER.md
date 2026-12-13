# OpenAI Provider Adapter

## Implementation

`OpenAIProvider` implements the provider-neutral `LLMProvider` protocol using
the official OpenAI Python SDK and the Responses API.

- Uses `responses.parse(..., text_format=LLMAssessmentResponse)` for Pydantic
  Structured Outputs.
- Sends the fixed system instructions separately from serialized source blocks.
- Sets `store=False` (not a zero-retention guarantee).
- Requests Standard processing with `service_tier="default"`.
- Requests implicit prompt caching with minimum TTL `30m`.
- Captures cached input, cache-write and reasoning token counts.
- Preserves missing usage details as null, not zero.
- Captures allowlisted execution metadata separately from model output.
- Disables SDK automatic retries (`max_retries=0`) for the default client.
- Uses a bounded output-token setting and a finite request timeout.
- Rejects non-completed responses and missing parsed output.
- Converts provider and parsing failures to sanitized application exceptions.
- Does not log request content or credentials.
- Requires an explicit model ID; it does not guess or silently select one.

## Configuration

The adapter accepts an injected SDK-compatible client for tests. Production
composition should create the SDK client from the `OPENAI_API_KEY` environment
variable or a secret manager, and inject it into the adapter.

The model ID must be configured separately after confirming that the selected
model is available to the API project. A ChatGPT product model label is not
proof that an identically named API model ID exists.

Do not commit API keys, real manuscript text, or request/response payloads.

## Invocation boundary

All live assessments must use [ExternalMethodologyService](../src/editorial_pipeline/screening/external_methodology.py).
The adapter alone cannot authorize a transfer. The service performs the
following checks before dispatch.

1. Revalidates the processing request and journal policy.
2. Checks the deployment-controlled `ProviderRegistry` for the exact provider
   and model pair.
3. Enforces data-classification restrictions.
4. Reserves the maximum estimated cost against a shared budget ledger.
5. Persists dispatch intent and rechecks the shared budget ledger.
6. Dispatches only after all checks pass.

No UI or user-controlled configuration may instantiate an approved registry
or bypass that service.

## Response handling

A successful HTTP request is not sufficient. The response must have completed
status and a non-null parsed Pydantic object. The service settles known usage
before applying the output guard and validating source locations.
`ScreeningPipeline` also verifies evidence and builds report provenance.
The [scientific runner](../scientific_benchmark/README.md) checkpoints the
structured service response and execution metadata for human adjudication.

Refusals, incomplete outputs, API failures and invalid structured responses
must result in a sanitized failure. Do not retry automatically until request
idempotency and billing behavior are explicitly designed.

Known token usage is settled before scientific output validation,
including usage associated with incomplete or rejected responses.
Unknown billing retains the full reservation and blocks further calls.

## Synthetic smoke entry point

The separate `scientific_benchmark.api_smoke` CLI defaults to dry-run. Its
live path requires explicit local approval and credentials, rejects CI,
uses fixed M001 data, disables retries and writes a durable attempt marker
before dispatch. Keep its private ledger and result outside Git. Do not
remove the marker to retry a failed or uncertain call. See
[preflight configuration](API_PREFLIGHT_CONFIGURATION.md). One authorized synthetic M001 call was completed on 2026-12-10.
Additional live execution remains unapproved.

## Limitations

M001 demonstrated model access and structured response acceptance.
Mock-based CR-02 tests verify detailed usage handling and explicit cache options.
The revised cache configuration and billing estimates remain unverified live.
A minimum cache TTL of 30 minutes is not a maximum retention period.
Neither store=False nor synthetic smoke success establishes confidentiality,
scientific accuracy or production readiness.
