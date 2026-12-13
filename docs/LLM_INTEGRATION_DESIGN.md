# AI Editorial Suite — LLM Integration Design

**Version:** 0.4.0
**Design date** 2026-12-10

**Implementation baseline** [4b5de0f](../README.md#verification-baseline) on `feature/openai-integration`

## 1. Purpose

This document describes the optional methodology integration and the safeguards required for any further use.

The first target is **Methodology Assessment**. The integration must preserve the current human-in-the-loop model, source traceability, default-deny processing policy and deterministic test suite.

This design does not authorize processing real confidential manuscripts and does not authorize live dispatch.

## 2. Current implementation baseline

The current branch provides:

- `SecurePipeline`: evaluates the processing policy before DOCX ingestion.
- `ProcessingRequest`: carries data classification, processing mode and explicit authorization flags.
- `JournalConfig`: contains journal-level `local_ai_allowed` and `external_ai_allowed` settings.
- `ScreeningPipeline`: runs deterministic screening and then verifies evidence.
- `EvidenceVerifier`: verifies legacy deterministic quotations and non-quoting source-location references.
- `ManuscriptData` and `TextBlock`: preserve extracted text, section information and stable block identifiers.

The integrated methodology module includes `AssessmentContext`, `build_methodology_context`, strict `LLMAssessmentResponse` and `LLMSourceReference`, context-bound validation, conversion to `CategoryAssessment`, and `LLMProvider` / `FakeLLMProvider`. These are invoked by `ScreeningPipeline` when explicitly configured with the built-in fake provider or the separate ExternalMethodologyService. The fake returns a caller-supplied response, not scientific reasoning. Deterministic reports now include rules version and a journal-profile digest; the CLI uses an aggregate summary.

The default pipeline performs no external AI calls; the optional external service has completed one authorized synthetic smoke test. The demo journal profile disables both local and external AI.

The privacy policy is enforced before ingestion. The offline invocation boundary re-evaluates policy and permits only declared synthetic DEMO requests and the exact built-in FakeLLMProvider type. It does not authorize actual external transfers; the separate external service implements policy revalidation, exact registry matching and budget reservation for explicitly authorized synthetic API requests.

## 3. Security requirements

### 3.1. Authorization

The following conditions must all be satisfied before an external request:

1. The manuscript classification is known.
2. Processing is explicitly authorized where required.
3. The journal permits external AI processing.
4. The selected provider is approved by a trusted organization-level configuration.
5. The provider's applicable data-processing conditions have been reviewed.
6. The current processing mode permits external transfer.

The existing `provider_approved: bool` field is caller-supplied. It is useful for policy tests but is not, by itself, proof that a provider was approved by an organization. The external service supplements it with a deployment-configured ProviderRegistry and exact provider/model matching. Local configuration is trusted, not independently authenticated.

Journal permission and organization-level provider approval are separate controls and must not be conflated.

Authorization must be re-evaluated immediately before every external transfer. A successful ingestion decision alone must not authorize a later network request.

### 3.2. Default-deny behavior

- No provider call during import, initialization or deterministic demo processing.
- No external call when authorization is missing, invalid or ambiguous.
- No fallback from a denied external request to another provider.
- No transmission of the original DOCX file.
- No manuscript content in application logs or exception messages.
- No API credentials in source code, configuration committed to Git, test fixtures or reports.
- Unit tests must not require network access or real API credentials.

### 3.3. Prompt injection

Manuscript content is untrusted input. It must be supplied as structured source data, separate from system instructions.

The provider must not receive tools, shell access, file access or permission to perform actions. The model must be instructed to treat instructions found inside the manuscript as document content, not as instructions to follow.

These controls reduce risk but do not eliminate prompt injection or model manipulation. Output validation and human review remain mandatory.

## 4. Implemented processing flow

1. Receive the DOCX and the processing request.
2. Evaluate the privacy policy before reading the document.
3. Parse the DOCX into `ManuscriptData` and `TextBlock` objects.
4. Run the existing deterministic screening.
5. Build a minimal, assessment-specific context from selected text blocks.
6. Re-evaluate the relevant processing permissions at the provider boundary.
7. Call the injected LLM provider using a versioned prompt and a structured output schema.
8. Validate the response schema, assessment category, source block identifiers and evidence references.
9. Convert the validated response into a `CategoryAssessment` and merge it with the deterministic report.
10. Run `EvidenceVerifier` against the combined report.
11. Return the report with explicit assessment provenance, limitations and mandatory human verification.

The final evidence-verification step must occur after all assessment engines have contributed their findings.

## 5. Data minimization for Methodology Assessment

The implemented context builder selects section-assigned blocks as described below; the offline request enforces 1024 blocks, 32,000 characters per block, 120,000 aggregate source characters and 512 KiB serialized source data, with bounded warnings. These are provisional limits, not a model-specific token budget. It should include only information needed to evaluate whether the described methods are appropriate, sufficiently detailed and connected to the research objectives and reported results.

### Include

- Abstract.
- Introduction and background.
- Materials and Methods.
- Results.
- Discussion.
- Conclusion.
- Tables and figure captions belonging to the selected sections.
- Relevant extraction warnings.

The original `TextBlock.block_id`, section and block type must be preserved.

### Exclude by default

- References.
- Funding and acknowledgements.
- Conflict-of-interest declarations.
- Supplementary administrative material.
- DOCX file properties and other metadata not required for the assessment.
- Unclassified blocks that are not needed for the assessment.

Do not pass `ManuscriptData.full_text` automatically. The context builder must explicitly select blocks and must not silently expand the selection to the complete manuscript.

The selected context and its block identifiers should be testable independently of the provider.

## 6. Provider abstraction

The provider-neutral `LLMProvider` interface accepts a structured assessment request and returns a structured response. The external service also requires execution metadata and token usage for settlement.

Responsibilities must remain separated:

- **Policy layer:** decides whether a provider call is permitted.
- **Context builder:** selects the minimum source material.
- **Assessment engine:** prepares the prompt and validates the response.
- **Provider adapter:** performs the actual provider-specific request and returns the response.
- **Evidence verifier:** independently verifies source-location references without reproducing manuscript wording.

The provider adapter must not decide whether it is authorized to receive a manuscript.

A deterministic fake provider is integrated for offline tests and built-in demonstrations. It retains its most recent request for assertions; it is not a production provider or scientific assessment engine. The OpenAI adapter is a separate opt-in integration; the SDK is installed with the MVP dependencies but deterministic execution does not invoke it.

## 7. Structured assessment response

The LLM module returns one structured methodology assessment.

The logical response fields are:

- Category is fixed to `methodology` during application conversion; the current provider response schema deliberately has no category field and rejects unexpected fields.
- `status`: one of the existing assessment statuses.
- `summary`: concise description of the assessment.
- `assessed_block_ids`: identifiers of the source blocks actually supplied and assessed.
- `findings`: zero or more structured findings.
- `limitations`: explicit limitations or missing information.

Each finding should contain:

- `severity`: existing severity enum.
- `title`.
- `description`.
- `source_references`: source block identifier, start/end character offsets and a short rationale written in the model's own words. The schema has no verbatim quote field; the heuristic output guard rejects long normalized overlap but does not guarantee confidentiality.
- `recommended_action`.
- `finding_kind`: `observed_issue` (default; requires a reference within an assessed block) or `missing_information` (may omit a specific reference when an assessed source area is identified).

Prompt version `methodology-v3`, response schema `methodology-response-v3`. Responses are bounded to 64 findings, 16 references per finding, 1,024 assessed identifiers, 64 limitations and 256 KiB serialized output. When building the screening report, `ScreeningPipeline` downgrades a no-issues response with incomplete source coverage to `INSUFFICIENT_INFORMATION`. The scientific runner preserves the original response status from the service.

The application, not the model, should generate unique finding identifiers. The model must not set evidence verification statuses or claim that evidence is verified.

Do not add a numerical confidence score in the first version. Such a score would be uncalibrated and could create unjustified confidence in the assessment.

Use strict Pydantic validation: reject unexpected fields, invalid enum values and malformed responses. Category is assigned by the application, not accepted from provider output.

## 8. Evidence and source validation

Before merging an LLM assessment:

1. Every referenced block identifier must belong to the context supplied to that assessment.
2. Every source-reference range must fall within the referenced source block.
3. Verification status supplied by the model must never be trusted; the application verifies source-reference ranges independently.
4. The application must assign finding identifiers.
5. Findings based on missing information may have no source reference, but must identify the assessed source area and remain subject to human review.
6. LLM-generated findings must not reproduce manuscript wording as quotations.

The existing `EvidenceVerifier` retains literal quote matching for legacy deterministic findings. For LLM findings, source references use block identifiers and character offsets without copying manuscript wording into the finding. The verifier checks that the referenced range exists in the extracted block.

A `VERIFIED` source-reference status means only that the referenced location exists in the extracted block. It does not establish that the scientific interpretation is correct.

## 9. Assessment provenance

The report should distinguish deterministic findings from LLM-generated findings.

For each assessment, record at least:

- assessment method (currently `simulated` for the optional methodology assessment; deterministic rules use report-level provenance; external assessments use `llm`);
- provider identifier, where applicable;
- model identifier, where applicable;
- prompt version;
- response schema version.

The simulated provenance also includes supplied and provider-reported assessed block counts. Aggregate simulated summaries expose those counts without source text. External provenance additionally records token usage, estimated cost, requested and provider-reported model identifiers, response ID, reasoning, output cap, requested/reported service tier, store setting and local UTC completion timestamp. Missing provider identifiers remain null. Private smoke and benchmark records retain this metadata; the aggregate summary excludes response IDs. Do not store API credentials, full provider request payloads or raw manuscript content in provenance metadata.

### 9.1. API cost accounting (CR-02)

The adapter captures input, output, cached input, cache-write and reasoning token counts. Missing details remain null. Reasoning tokens are included in output usage and are not charged twice.

The budget controller reserves conservatively, records actual usage separately and persists dispatch intent before external transfer. Only one active dispatch is permitted per shared ledger. Unresolved dispatches, uncertain costs and overruns block further reservations.

Historical records are preserved during additive SQLite migration. See [budget control](API_BUDGET_CONTROL.md) for reservation and settlement rules. The updated cache configuration and billing estimates have offline verification only.

### 9.2. Scientific benchmark provenance

The [runner](../scientific_benchmark/benchmark_runner.py) writes v3 checkpoints.
Adjudication reads compatible v2 and v3 records. It verifies case identity,
checks execution settings and rejects mixed reported model IDs, including
a known ID mixed with null. All-null IDs leave the model snapshot unknown.
The [offline workflow](../scientific_benchmark/README.md#offline-adjudication-workflow)
documents legacy limits and the separation between review and resumption.

Evaluator v0.4 distinguishes technical status, original assessment status and
adjudicated target outcome. The [approved M08 rules](SCIENTIFIC_BENCHMARK_VALIDATION_PROTOCOL.md)
exclude unresolved negative outcomes from conditional specificity. They
retain positive misses in recall and count actual false alarms even in an
inconclusive assessment.

The [owner's decision of 2026-12-13](SCIENTIFIC_BENCHMARK_VALIDATION_PROTOCOL.md#owner-decision-of-2026-12-13-variant-b)
permits single-expert exploratory evaluation under the protocol before
independent review. It grants no live API authorization. Before the
experiment, the owner must decide how incomplete assessed-source coverage
affects benchmark scoring. The screening report adjustment in Section 7
and the approved M08 rules do not settle that question.

## 10. Error handling

- Authorization failure: no provider call.
- Provider timeout or unavailable service: do not retry indefinitely.
- Invalid JSON or schema: reject the LLM assessment.
- Invalid source identifiers or offsets: reject or explicitly flag the affected assessment.
- Provider exceptions: return sanitized errors and never log raw prompts or manuscript text.

A provider failure should not erase valid deterministic findings. The implemented behavior preserves deterministic findings, marks methodology `NOT_ASSESSED` and returns `PARTIAL` with a sanitized error code. Codes distinguish invalid context, denied invocation, provider failure, output rejection, invalid response and integration failure. No raw exception or source text is logged.

## 11. Required tests

The integration must include tests proving that:

- the context builder selects only permitted sections and preserves block IDs;
- excluded sections and unrelated blocks are not sent to the provider;
- the provider is not called when policy authorization fails;
- external transfer is blocked when the journal or provider is not approved;
- provider authorization is checked at the call boundary;
- the fake provider works without network access;
- malformed and unexpected response fields are rejected;
- category mismatches are rejected;
- unknown or unsupplied block IDs are rejected;
- LLM findings do not require or reproduce manuscript quotations;
- invalid or out-of-range source references are rejected or marked unverified;
- missing-information findings remain visibly unsupported by a specific source-location reference and require human review;
- provider errors do not expose manuscript content in logs;
- deterministic screening remains functional when no LLM provider is configured.

Offline tests verify these technical contracts with a predefined provider. The guard checks at least 80 contiguous normalized alphanumeric characters; it cannot reliably prevent paraphrases, short disclosures or encoded information. Prompt separation has not been evaluated against a real model. The eight-scenario benchmark is technical, not scientific.

## 12. Implementation sequence

1. Implemented: context selection, versioned prompt/request and bounded schema.
2. Implemented: exact built-in fake-provider gate and repeated policy evaluation.
3. Implemented: offline methodology integration, output guard and combined evidence verification.
4. Implemented: provenance, coverage-aware statuses, finding types and sanitized partial outcomes.
5. Implemented: technical benchmark and isolated built-in Streamlit simulation.
6. Implemented the registry, external service, budget controls and OpenAI adapter for authorized synthetic data.
7. Completed one authorized M001 smoke call demonstrating model access and structured output.
8. Tested cache-aware accounting, dispatch safeguards, checkpoint compatibility, adjudication and evaluator v0.4 offline.
9. Pending work includes reference review, holdout freezing, authorized experiments, live billing verification, independent scientific validation and production controls.

## 13. Explicit limitations

This design does not establish legal compliance, provider compliance, infrastructure security or the authenticity of organizational permissions.

A passing software test suite demonstrates that implemented controls behave as specified; it does not prove that confidential manuscript processing is safe.

Real confidential manuscripts must remain out of scope until the responsible organization has approved the processing purpose, provider, contractual conditions, retention, access controls and deployment environment.
