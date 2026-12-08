# AI Editorial Suite
## Pre-Desk Review MVP Specification

Version: 0.2.4
Status: Target MVP specification with implemented baseline
Date: 2026-12-08

## 1. Project objective

AI Editorial Suite is a modular, human-in-the-loop
system designed to support scientific journal editors
during editorial screening.

The system identifies potential scientific,
methodological, statistical and formal issues
before a manuscript is sent to peer review.

The system does not make publication decisions
and does not replace expert peer review.

## 2. MVP scope

### Target MVP scope (not all implemented)

- DOCX manuscript ingestion
- Manuscript structure recognition
- Configurable journal requirements
- Scientific and editorial screening
- Evidence-based findings
- Evidence verification
- Structured editorial reports
- Privacy and processing controls
- Scientific performance evaluation

### Excluded

- Automated publication decisions
- Plagiarism detection
- AI-generated text detection
- Automated research misconduct determination
- Language correction
- Editorial management system integration
- Reviewer matching (deferred to a later phase)
- PDF and LaTeX ingestion (deferred to a later phase)
- OCR and advanced image analysis

The MVP demonstrates one fictional journal, Synthetic Journal of Analytical Science, using a single shared JSON profile at `src/editorial_pipeline/config/journal_config.json`. Its requirements are illustrative. The screening engine remains journal-independent; multi-journal selection is deferred.

### Current implemented baseline

- Authorization-controlled DOCX ingestion with resource preflight, section hierarchy and extraction warnings.
- Configurable immutable journal profile; deterministic completeness, formal requirements and figure/table consistency checks.
- Independent evidence verification, internal structured reports, rules version and canonical journal-config SHA-256 digest.
- Aggregate CLI output and local synthetic-only Streamlit UI; no controlled report export or persistence.
- Opt-in synthetic-only methodology simulation integrated into screening, with bounded versioned requests/responses, provenance, source validation, overlap guard and partial-processing behavior.

Scope, methodology and statistics remain NOT_ASSESSED in the deterministic pipeline. An experimental OpenAI adapter, trusted-configuration registry, budgeted synthetic-only invocation, execution provenance and offline adjudication bridge are implemented. Live API compatibility, independent scientific benchmarking and controlled production persistence remain future work. A local UI is available for synthetic documents only; uploaded files have aggregate output, built-in fixtures have detailed findings.

## 3. Assessment categories

- Scope compliance
- Methodology
- Statistics
- Internal consistency
- Completeness

Assessment requirements must account for
the manuscript type and journal policy.

## 4. System architecture

1. Privacy and policy validation
2. Document ingestion
3. Manuscript structure recognition
4. Editorial screening
5. Evidence verification
6. Report generation
7. Controlled report persistence
8. Human editorial verification

The target architecture combines deterministic rules and language models. Deterministic screening is the default. An optional offline fake provider contributes methodology findings before final evidence verification; rejected simulations preserve deterministic findings with PARTIAL status. The CLI remains deterministic and aggregate-only. The real-provider adapter is implemented but not live-validated; external invocation is explicit and synthetic-only. Production persistence remains outstanding.

## 5. Core data models

- JournalConfig
- ManuscriptData
- TextBlock
- Finding
- Evidence
- ScreeningReport
- ReportProvenance
- ScreeningSummary
- SourceReference (non-quoting methodology pointers)
- AssessmentProvenance (simulated assessment metadata)
- LLMProvenance and APIExecutionMetadata (external assessment metadata)

## 6. Finding severity

- CRITICAL: Potential fundamental issue
- MAJOR: Potential substantial issue
- MINOR: Potential limited issue
- INFO: Editorial information

Severity does not constitute an editorial decision.

## 7. Assessment status

- NO_ISSUES_DETECTED
- ISSUES_DETECTED
- NOT_ASSESSED
- NOT_APPLICABLE
- INSUFFICIENT_INFORMATION

Absence of detected issues does not demonstrate
scientific correctness.

## 8. Finding requirements

Each finding should contain:

- Unique identifier
- Assessment category
- Severity
- Title
- Description
- Source location
- Supporting evidence, where applicable
- Evidence verification status
- Recommended editorial action

Missing information must be reported separately
from positively identified contradictions. Simulated findings identify their kind; observed issues require an assessed source reference. Missing-information findings require an assessed source area but may omit a specific pointer. A no-issues response with incomplete source coverage becomes INSUFFICIENT_INFORMATION.

## 9. Privacy and security

- Demo mode is the default operating mode.
- External API access is disabled by default.
- Real confidential documents are out of scope for the current implementation, regardless of caller-supplied authorization flags.
- Local processing must respect journal policy.
- Manuscript content must not be logged by default.
- Manuscript content is treated as untrusted input.
- API credentials must not be stored in source code.
- The current ingestion limits are 25 MiB input, 100 MiB declared uncompressed archive, 32 MiB per member and 2,048 archive members. These are not a full parser sandbox.
- Internal reports contain source text; only the aggregate summary is intended for default CLI and uploaded-document UI presentation. Detailed display is restricted to freshly generated built-in synthetic fixtures.
- Confidential documents and generated reports
  must not be committed to version control.
- Reports require controlled storage and retention.

## 10. Processing modes

### Demo mode

Synthetic or appropriately licensed public documents.
No external AI calls. This is the only supported CLI mode. The local UI accepts synthetic documents only.

### Local mode (policy scenario; AI integration pending)

Local document processing and local language models.
Subject to institutional and journal authorization.

### API mode (experimental synthetic-only integration)

External language model processing.
Requires explicit authorization and appropriate
provider data-processing conditions. The separate one-shot M001 smoke entry point defaults to dry-run; the ordinary CLI and UI do not expose live calls. No live dispatch is approved yet.

## 11. Scientific evaluation

Performance metrics:

- Precision
- Recall
- F1-score
- False-positive rate
- Evidence accuracy
- Repeatability
- Processing time
- Processing cost

Evaluation will use synthetic manuscripts and
appropriately licensed public scientific documents
with independently annotated reference findings.

The eight-scenario offline contract benchmark checks technical behavior only; it cannot measure scientific accuracy because responses are predefined. A separate 60-case synthetic scientific benchmark (20 development, 40 test) uses three planned repetitions, checkpoint identity, and manual adjudication. Reference labels remain independently unverified; no live results exist.

## 12. Testing requirements

- Unit tests must run without API credentials.
- Unit tests must not require internet access.
- External services must be mocked in unit tests.
- Synthetic documents should be generated dynamically.
- Integration tests must be separated from unit tests.
- Scientific evaluation must be reproducible.
- Privacy controls must be explicitly tested.

CI runs the regression suite and synthetic demo on Windows and Ubuntu, Python 3.11 and 3.14; Ruff lint/format and combined statement/branch coverage (minimum 95%) are blocking checks. pip-audit checks resolved MVP dependencies on Linux/Python 3.11. Verified baseline: 608 tests, 97.46% scoped coverage, six successful jobs at [b553e33](https://github.com/matborkowski/ai-editorial-suite/actions/runs/47169981202). No real provider credentials are required.

Verified pre-review baseline: [df40c32](https://github.com/matborkowski/ai-editorial-suite/actions/runs/47674900966), 2026-12-06: 774 regression tests, four UI smoke tests, eight successful CI jobs and 97.70% scoped combined statement/branch coverage. Post-review changes require fresh verification.

## 13. Definition of done (target, not yet satisfied)

The MVP is complete when:

- Supported documents can be processed reliably.
- Extraction limitations are reported.
- Findings follow a validated data schema.
- Source evidence can be traced and checked.
- Unauthorized external processing is blocked.
- Structured screening reports can be generated.
- Unit tests pass without external API access.
- Scientific screening performance is documented.
- Final editorial decisions remain human-controlled.

## 14. Limitations

The system cannot guarantee scientific correctness,
detect every methodological issue or establish
research misconduct.

Extracted text may differ from the original document
structure, particularly in complex DOCX files.

Verification that a source excerpt exists does not
establish that the associated scientific claim
is correct.

All generated findings require human verification. Test coverage does not measure scientific accuracy. The deterministic baseline can be merged independently of the remaining target MVP criteria. See [privacy policy](PRIVACY_POLICY.md) and [LLM integration design](LLM_INTEGRATION_DESIGN.md).


## 15. Document format strategy

The MVP focuses exclusively on DOCX manuscripts,
reflecting the submission workflow of the target
scientific journals.

DOCX provides access to document structure,
paragraphs, headings and table content before
production-stage conversion to PDF.

PDF and LaTeX support may be introduced in future
versions if justified by editorial requirements.

This decision reduces implementation complexity
and prioritizes the reliability of scientific
and editorial screening.
