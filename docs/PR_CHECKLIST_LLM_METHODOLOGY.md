# Pull Request Checklist — Deterministic MVP and LLM Methodology Foundation

Pre-review baseline: [df40c32](https://github.com/matborkowski/ai-editorial-suite/actions/runs/47674900966), 2026-12-06. Checked items describe the implemented and tested baseline, not a production approval.

## Implemented foundation

- [x] Deterministic screening remains available and no real provider or external model call is integrated.
- [x] Authorization is evaluated before document ingestion; retired pipeline steps are disabled.
- [x] DOCX archive limits, strict immutable journal configuration and hierarchical section handling are implemented.
- [x] Methodology context is built from explicitly selected blocks; full text is not implicitly passed.
- [x] Recognized administrative sections and unassigned blocks are excluded; source IDs and order are retained.
- [x] Strict provider-neutral schemas reject unexpected fields, invalid statuses and inconsistent findings.
- [x] Source IDs and offset bounds are validated against the supplied context.
- [x] Application assigns methodology category, finding IDs and verification status; schema has no quotation field.
- [x] Deterministic evidence starts unverified and is checked independently; structural consistency quotations remain available internally.
- [x] Deterministic report provenance and aggregate CLI summary are implemented.
- [x] Human review is required; verified source locations do not establish scientific correctness.

## Verified CI baseline

- [x] Pre-review CI: eight successful jobs, 774 regression tests, four UI smoke tests, 97.70% scoped combined coverage.
- [x] Technical benchmark: eight scenarios; manual UI success and rejection paths inspected.
- [ ] Verify post-review changes with fresh local and CI checks.
- [ ] Confirm latest base/head and absence of unintended files or generated artifacts before merge.

## Offline integration and future real-provider gates

- [ ] Trusted organization-level provider approval and authorization at every actual transfer boundary.
- [x] Versioned prompts and provider request envelope; bounded contexts and response payloads.
- [x] Fake-provider end-to-end integration, including denial before provider call and no external network access.
- [x] Offline prompt separation and heuristic long-overlap guard; real-model prompt-injection and leakage evaluation remain pending.
- [x] Partial-processing status and preservation of deterministic results on provider failure.
- [x] Sanitized provider failures; integrated provenance and final evidence verification.
- [ ] Controlled report export, retention, access control, and independent deployment security review.
- [ ] Scientific benchmark with independent reference annotations and documented performance.
- [ ] Organizational approval before any confidential processing or real-provider deployment.

Code review CR-001–CR-006 addressed in code and documentation; regression and UI verification of the corrections is pending. No confidential manuscript processing is authorized by completing this checklist. See [privacy policy](PRIVACY_POLICY.md) and [LLM integration design](LLM_INTEGRATION_DESIGN.md).
