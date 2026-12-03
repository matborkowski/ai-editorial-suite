# AI Editorial Suite — LLM Integration Design

**Version:** 0.1.1  
**Status:** Provider-neutral foundations implemented; integration pending  
**Date:** 2026-12-03  
**Target branch:** `feature/mvp-security-and-evidence`  
**Verified baseline:** `b553e339658bb5217ac49d395deb0a8918e4a6c8`

## 1. Purpose

This document defines the proposed architecture for introducing language-model assessments into the existing deterministic screening pipeline.

The first target is **Methodology Assessment**. The integration must preserve the current human-in-the-loop model, source traceability, default-deny processing policy and deterministic test suite.

This design does not authorize processing real confidential manuscripts and does not implement an external provider connection.

## 2. Current implementation baseline

The current branch provides:

- `SecurePipeline`: evaluates the processing policy before DOCX ingestion.
- `ProcessingRequest`: carries data classification, processing mode and explicit authorization flags.
- `JournalConfig`: contains journal-level `local_ai_allowed` and `external_ai_allowed` settings.
- `ScreeningPipeline`: runs deterministic screening and then verifies evidence.
- `EvidenceVerifier`: verifies legacy deterministic quotations and non-quoting source-location references.
- `ManuscriptData` and `TextBlock`: preserve extracted text, section information and stable block identifiers.

The standalone methodology foundation additionally includes `AssessmentContext`, `build_methodology_context`, strict `LLMAssessmentResponse` and `LLMSourceReference`, context-bound validation, conversion to `CategoryAssessment`, and `LLMProvider` / `FakeLLMProvider`. These are tested offline but not invoked by `ScreeningPipeline`. The fake returns a caller-supplied response, not scientific reasoning. Deterministic reports now include rules version and a journal-profile digest; the CLI uses an aggregate summary.

The current pipeline performs no external AI calls. The demo journal profile disables both local and external AI.

The privacy policy is enforced before ingestion. Authorization for a future external transfer must also be checked at the actual provider-call boundary; the current implementation does not yet have such a boundary.

## 3. Security requirements

### 3.1. Authorization

The following conditions must all be satisfied before an external request:

1. The manuscript classification is known.
2. Processing is explicitly authorized where required.
3. The journal permits external AI processing.
4. The selected provider is approved by a trusted organization-level configuration.
5. The provider's applicable data-processing conditions have been reviewed.
6. The current processing mode permits external transfer.

The existing `provider_approved: bool` field is caller-supplied. It is useful for policy tests but is not, by itself, proof that a provider was approved by an organization. Before real provider integration, replace or supplement it with a trusted provider registry and an explicit provider identifier.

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

## 4. Proposed processing flow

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

The implemented context builder selects section-assigned blocks as described below; a future integrated engine must additionally establish suitable context size and sensitivity limits. It should include only information needed to evaluate whether the described methods are appropriate, sufficiently detailed and connected to the research objectives and reported results.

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

Introduce a provider-neutral interface, for example `LLMProvider`, with a method that accepts a structured assessment request and returns a structured response.

Responsibilities must remain separated:

- **Policy layer:** decides whether a provider call is permitted.
- **Context builder:** selects the minimum source material.
- **Assessment engine:** prepares the prompt and validates the response.
- **Provider adapter:** performs the actual provider-specific request and returns the response.
- **Evidence verifier:** independently verifies source-location references without reproducing manuscript wording.

The provider adapter must not decide whether it is authorized to receive a manuscript.

A deterministic fake provider is implemented for standalone offline tests. It retains its most recent context for assertions; it is not a production provider or scientific assessment engine. A real provider adapter should be a separate, optional integration and must not become a dependency of the deterministic MVP.

## 7. Structured assessment response

The first LLM module should return one methodology assessment, not an unrestricted editorial report.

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
- `source_references`: source block identifier, start/end character offsets and a short rationale written in the model's own words. The schema has no verbatim quote field; avoiding reproduction in free-text fields remains a requirement not guaranteed by schema validation.
- `recommended_action`.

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

- assessment method (`deterministic` or `llm`);
- provider identifier, where applicable;
- model identifier, where applicable;
- prompt version;
- response schema version.

Do not store API credentials, full provider request payloads or raw manuscript content in provenance metadata.

## 10. Error handling

- Authorization failure: no provider call.
- Provider timeout or unavailable service: do not retry indefinitely.
- Invalid JSON or schema: reject the LLM assessment.
- Invalid source identifiers or offsets: reject or explicitly flag the affected assessment.
- Provider exceptions: return sanitized errors and never log raw prompts or manuscript text.

A provider failure should not erase valid deterministic findings. The preferred behavior is to preserve the deterministic report, mark the LLM category as `NOT_ASSESSED`, add a clear limitation and return an explicit partial-processing status. This requires a deliberate extension of `PipelineStatus` and dedicated tests.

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

The existing foundation verifies schema and location constraints, not provider authorization, prompt-injection resistance or prevention of copying in free text. Full integration tests remain required.

## 12. Implementation sequence

1. Done: assessment-specific context builder.
2. Done for foundations: strict response models and context model; provider request/prompt envelope remains pending.
3. Done: provider protocol and deterministic fake provider.
4. Pending: trusted provider approval and transfer-boundary authorization.
5. Pending: integrate Methodology Assessment into `ScreeningPipeline`.
6. Pending: merge LLM assessment and run final evidence verification over combined results.
7. Partially done: deterministic provenance; LLM assessment provenance and partial-processing behavior remain pending.
8. Pending: optional real provider adapter only after relevant controls and approval.

## 13. Explicit limitations

This design does not establish legal compliance, provider compliance, infrastructure security or the authenticity of organizational permissions.

A passing software test suite demonstrates that implemented controls behave as specified; it does not prove that confidential manuscript processing is safe.

Real confidential manuscripts must remain out of scope until the responsible organization has approved the processing purpose, provider, contractual conditions, retention, access controls and deployment environment.
