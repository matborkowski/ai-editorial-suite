# AI Editorial Suite — Privacy and Security Policy

**Version:** 0.4.0
**Date:** 2026-12-10
**Status:** Implemented deterministic, simulation and experimental synthetic-only API controls; one synthetic smoke completed; confidential deployment not approved.

## 1. Purpose and scope

This repository is an experimental, human-in-the-loop editorial screening toolkit. This document describes implemented technical controls and future security requirements, not a legal privacy notice, certification or organizational approval.

The supported CLI is demo-only: synthetic documents and appropriately authorized public documents. The local UI is more restrictive: synthetic documents only. Do not process real confidential manuscripts, including unpublished submissions, through the current implementation or upload them to development services.

## 2. Principles

Default deny; explicit authorization; data minimization; separation of policy and source data; controlled transfer; human oversight; defense in depth.

## 3. Classification and modes

- SYNTHETIC: artificial test and demonstration material.
- PUBLIC: publicly accessible material with appropriate permission for the intended processing. Public availability alone does not establish permission.
- CONFIDENTIAL: unpublished or otherwise restricted material.
- UNKNOWN: classification is not established; deny processing.

The policy evaluator models DEMO (no external AI transfer), LOCAL (future local AI) and API (external AI) modes. LOCAL remains a policy scenario; the experimental API service is restricted to authorized synthetic material.

## 4. Authorization matrix

The table describes the implemented policy decision logic, **not approval to use real documents or transfer data**.

| Classification | DEMO | LOCAL | API |
| --- | --- | --- | --- |
| Synthetic | Allowed | Local permission | External permission + provider approval |
| Public | Processing authorization | Processing authorization + local permission | Processing authorization + external permission + provider approval |
| Confidential | Denied | Processing authorization + local permission | Processing authorization + external permission + provider approval |
| Unknown | Denied | Denied | Denied |

Defaults: UNKNOWN, DEMO, all authorization and AI permission flags false. External transfer is denied unless an API-mode decision satisfies all relevant policy conditions.

The API and local policy decisions alone do not create an AI connection. Programmatic pipeline calls can accept conditionally authorized requests in these modes and perform deterministic ingestion. The CLI exposes DEMO only. No real confidential processing is approved even if a caller can construct an allowed decision.

## 5. Implemented controls

- `ProcessingRequest` rejects unexpected fields and coerced authorization booleans; requests and policy decisions are frozen models. Existing request instances are revalidated at policy evaluation, including values created through unchecked Pydantic construction or copying.
- `JournalConfig` rejects unknown fields, enforces strict boolean flags and integer limits, uses immutable collections and is revalidated at policy evaluation.
- `SecurePipeline` evaluates authorization before reading the DOCX. Denied or failed authorization does not invoke ingestion.
- `ScreeningPipeline` requires authorized ingestion before deterministic screening and runs independent evidence verification.
- Legacy runner, ingestion, review, language correction, reviewer recommendation and persistence steps are disabled. Retired standalone modules are not security-enforced public entry points.
- DOCX preflight uses one bounded snapshot: 25 MiB input, 100 MiB total declared uncompressed size, 32 MiB per archive member, 2,048 members. Duplicate member names, encrypted members and unsupported compression are rejected.
- Abstract and keyword metadata cannot reopen front matter after a recognized body or unknown structural heading. Unknown or ambiguous structural sections are left unassigned; methodology context selection includes only explicitly allowed sections and excludes unknown blocks.
- The provider-neutral schema rejects unexpected response fields and validates source IDs and offsets against the supplied context. The fake provider makes no network requests.
- The optional methodology invocation boundary re-evaluates policy and allows only declared synthetic DEMO material and the exact built-in fake provider, regardless of permissive API or local flags.
- Versioned bounded request and response schemas, assessed-block checks, application-assigned provenance and sanitized partial failure codes are implemented. The output guard rejects contiguous overlap of at least 80 normalized alphanumeric characters, but cannot prevent all source reproduction or leakage.

The separate external methodology service also enforces exact provider/model approval, explicit synthetic API authorization and persistent budget reservation before transfer. The fixed M001 smoke entry point requires explicit local approval, rejects CI execution, disables automatic retries and saves a durable attempt marker. It defaults to dry-run. One authorized fixed synthetic M001 call was completed on 2026-12-10. No real manuscript was transferred. Additional live calls remain unauthorized.

These are application-level controls; they do not sandbox Python, authenticate users, prevent direct calls to low-level utilities or establish complete resource isolation. Frozen models and validated declarations do not establish trusted authorization.

## 6. Data flow and handling

Supported flow: request and journal profile → policy decision → bounded DOCX ingestion → internal manuscript model → deterministic screening → evidence verification → internal report → allowlisted aggregate CLI summary.

Source content is retained in process memory in extracted blocks, sections, full text and other manuscript fields. Internal deterministic reports can contain the manuscript title and source quotations. Metadata evidence is limited to 240 characters per excerpt; structural consistency evidence retains entire source paragraphs. This is intentional for human traceability and is not an export-safe representation.

The ingestion result excludes its manuscript field from default serialization and repr. This does not redact internal reports, arbitrary debugging output or direct access to the manuscript object. Use `to_summary()` for aggregate presentation only; it exposes status, finding count, mandatory human-verification flag and category statuses. Accepted simulated summaries additionally expose a simulation marker and supplied/reported-assessed block counts. Do not serialize or publish the complete internal result.

The supported ordinary CLI and UI do not persist reports. Experimental smoke and benchmark paths persist synthetic structured results, execution metadata and budget records locally; use a private directory outside the repository. No production controlled storage, encryption at rest, retention schedule, deletion mechanism or access-control system is implemented. The fake provider retains its last request and predefined response in memory for testing. Do not treat process termination or garbage collection as verified secure deletion.

The synthetic demo generates its own test document and may display synthetic findings and evidence; it is not a safe template for displaying confidential reports.

### Local synthetic-only UI

The Streamlit demo requires a synthetic-document confirmation before
showing an uploader. The adapter checks confirmation and byte length,
evaluates policy before writing a fixed-name temporary DOCX, then calls
the existing authorized pipeline and returns only `ScreeningSummary`.
The pipeline rechecks policy before parsing. The temporary directory is
removed on normal completion or exception; this is not secure erasure.
The browser uploads data to the local Streamlit process, which buffers
the upload in memory before the adapter runs. User confirmation is not
proof of synthetic origin. Framework memory, browser state, abnormal
termination and operating system artifacts can retain data. No caching,
report persistence, external model calls or download are implemented by
the app. Aggregate results are displayed for the current run only.

A separate built-in detailed review selects a fixed fixture identifier from
the benchmark corpus, generates the document inside the server and returns
an explicit projection of findings and evidence for display. It accepts no
uploaded bytes or user-supplied paths. Uploaded documents remain aggregate-only.
Detailed views include synthetic source quotes, not real manuscript data.
Fixture annotations are clearly separated from actual engine findings.

A third UI mode selects only fixed built-in synthetic methodology scenarios and displays an explicit projection of predefined findings, source pointers, provenance and failure codes. It accepts no uploaded data or caller-selected provider. Rejected simulation output is not presented; deterministic counts are preserved.

Project settings bind the server to loopback, cap uploads at 25 MiB,
disable usage statistics, retain CORS/XSRF protections and suppress
detailed client errors. Settings may be overridden externally; this is
not an authenticated deployment or a network isolation guarantee.
Never upload real manuscripts or run the demo on a shared server.

## 7. Logging and development services

Supported pipeline logs use run identifiers and sanitized error messages rather than source text, titles, paths or raw exceptions. Do not enable uncontrolled debug logging, dump internal objects or send raw failures to telemetry services.

Use synthetic fixtures in GitHub, CI, issue trackers, chat tools and development artifacts. Never commit real manuscripts, private reviewer records, generated reports or credentials. Ignore rules are convenience controls, not comprehensive data-loss prevention. CI installs dependencies and queries vulnerability services; these network operations do not require manuscript content.

## 8. Required controls before any confidential deployment

- Organization-approved processing purpose, verified permissions, access control and trusted configuration; caller-provided flags are not proof.
- Provider-specific registry, explicit provider/model identification, contract and retention review, and authorization immediately before every actual transfer.
- Network isolation and egress controls, credential management, resource/time limits and parser isolation appropriate to the deployment.
- Prompt injection defenses, output validation and safeguards against source reproduction in free-text LLM fields.
- Controlled report display/export, secure persistence, retention and deletion, audit records and incident response.
- Independent security and privacy assessment, scientific benchmarking, human oversight and documented institutional approval.

The experimental adapter and transfer-boundary checks are implemented and mock-tested. One synthetic model execution has been completed. Provider retention behavior remains unverified. The invocation gate is not proof of source classification or organizational approval. The API request sets store=False; this is not a guarantee of zero retention or confidentiality. CR-02 configures implicit prompt caching with a minimum TTL of 30 minutes. The backend may retain cache entries longer. Explicit cache options have been tested locally, not against a live response. No real manuscripts may be transferred.

## 9. Threats and residual risks

Misclassification, untrusted configuration, accidental commits, logs and internal report disclosure, malicious archives or XML/table structures, incorrect section detection, prompt injection, model output leakage, provider retention and unauthorized access remain relevant. The source-location verifier confirms that an extracted range exists, not whether scientific reasoning is correct.

Local execution alone does not guarantee confidentiality. Dependency auditing reports known vulnerabilities for a particular resolved environment, not all vulnerabilities or complete supply-chain security.

## 10. Verification baseline

At commit [b553e33](https://github.com/matborkowski/ai-editorial-suite/commit/b553e339658bb5217ac49d395deb0a8918e4a6c8), [PR CI run 47169981202](https://github.com/matborkowski/ai-editorial-suite/actions/runs/47169981202) passed all six jobs on 2026-12-03: 608 regression tests, Ruff lint and formatting, 97.46% combined statement/branch coverage in the scoped quality job (95% threshold), and no known vulnerabilities reported by pip-audit for the resolved MVP dependencies on Linux/Python 3.11. The policy matrix covers 192 combinations; further tests cover authorization enforcement, configuration validation, extraction limits and sanitized errors.

These tests evaluate implemented behavior, not organizational permissions, legal compliance, production isolation, or scientific assessment accuracy.

Verified pre-review baseline: [df40c32](https://github.com/matborkowski/ai-editorial-suite/actions/runs/47674900966), 2026-12-06: 774 regression tests, four UI smoke tests, eight successful CI jobs and 97.70% scoped combined statement/branch coverage. Post-review changes require fresh verification.

## 11. Responsibility

The responsible editorial organization must verify permissions, journal policies, contractual and data protection obligations, provider conditions and infrastructure security before any deployment involving real restricted information. AI Editorial Suite does not replace these procedures.
