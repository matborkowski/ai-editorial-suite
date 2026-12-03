# Pull Request Checklist — Deterministic MVP and LLM Methodology Foundation

Baseline: [b553e33](https://github.com/matborkowski/ai-editorial-suite/commit/b553e339658bb5217ac49d395deb0a8918e4a6c8), 2026-12-03. Checked items describe the implemented and tested baseline, not a production approval.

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

- [x] [PR workflow 47169981202](https://github.com/matborkowski/ai-editorial-suite/actions/runs/47169981202): all six jobs successful.
- [x] 608 regression tests; Windows and Ubuntu, Python 3.11 and 3.14.
- [x] Ruff lint and formatting; 50 files in scope formatted.
- [x] Scoped combined statement/branch coverage 97.46%, minimum 95%.
- [x] No known vulnerabilities reported in resolved MVP dependency audit on Linux/Python 3.11.
- [ ] Final review of the complete PR, documentation changes and current CI status.
- [ ] Confirm latest base/head and absence of unintended files or generated artifacts before merge.

## Future LLM integration gates (not required to merge the standalone foundation)

- [ ] Trusted organization-level provider approval and authorization at every actual transfer boundary.
- [ ] Versioned prompts and provider request envelope; bounded contexts and response payloads.
- [ ] Fake-provider end-to-end integration, including denial before provider call and no external network access.
- [ ] Prompt-injection controls and output minimization, including source reproduction in free-text fields.
- [ ] Partial-processing status and preservation of deterministic results on provider failure.
- [ ] Sanitized provider failures; integrated provenance and final evidence verification.
- [ ] Controlled report display/export, retention, access control, and independent deployment security review.
- [ ] Scientific benchmark with independent reference annotations and documented performance.
- [ ] Organizational approval before any confidential processing or real-provider deployment.

No confidential manuscript processing is authorized by completing this checklist. See [privacy policy](PRIVACY_POLICY.md) and [LLM integration design](LLM_INTEGRATION_DESIGN.md).
