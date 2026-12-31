# OpenAI Provider Adapter

## Implementation

`OpenAIProvider` implements the provider-neutral `LLMProvider` protocol using
the official OpenAI Python SDK and the Responses API. Install the MVP
requirements with `openai>=2.45.0,<3.0.0`. The minimum SDK is exercised
with a local HTTP mock, including cache options and structured parsing.
This test cannot establish model access or live endpoint support.

- Uses `responses.with_raw_response.parse` with
  `text_format=LLMAssessmentResponse` for Pydantic Structured Outputs.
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

Use injected test doubles for offline checks. For an authorized synthetic
experiment, the trusted caller must own and close the SDK client and its
HTTP transport. Use an explicit `https://api.openai.com/v1` endpoint,
`max_retries=0`, the same finite positive numeric timeout on adapter and
SDK, and a transport with ambient proxies and redirects disabled. Keep
credentials in the deployment environment or a secret manager.

When no SDK client is injected, use the adapter as a context manager.
It creates and closes an isolated HTTP client. An injected client remains
owned by the caller. The adapter closes its own transport if SDK
initialization fails.

The service binds the exact keyword arguments to the installed parse
signature before reservation. For an OpenAI client it also checks the SDK
endpoint, retries, timeout and the HTTP client's open state, proxy
environment policy and redirect setting. The SDK has no public accessor
for the underlying client. If the expected HTTPX client is unavailable
the check denies dispatch. Re-run the SDK contract tests after upgrades.
Custom transport behavior, explicit proxy mounts and operating-system
network policy still require a trusted local configuration.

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
4. Checks SDK compatibility and client settings locally.
5. Reserves the maximum estimated cost against a shared budget ledger.
6. Persists dispatch intent and rechecks the shared budget ledger.
7. Dispatches only after all checks pass.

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

The adapter checks the response envelope and extracts usage before the SDK
parses the assessment. Both steps use the same buffered HTTP response.
A completed response with invalid assessment JSON or a schema violation
is rejected as `invalid_schema`. An incomplete response or absent assessment
remains a provider failure. The service settles reliable usage once in each
case. The benchmark stops and keeps the failed attempt unresolved even
after successful settlement. Rejected text is excluded from the checkpoint.

A truncated assessment inside a complete envelope can have reliable usage.
A truncated HTTP body, duplicate JSON keys in the envelope, or an unfinished
request cannot establish final usage. Unknown billing retains the full
reservation and blocks further calls.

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
