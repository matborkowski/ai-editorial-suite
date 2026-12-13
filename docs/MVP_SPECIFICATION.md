# AI Editorial Suite
## Pre-Desk Review MVP Specification

Target specification version 0.2.4 (2026-12-08). Implementation notes reflect `4b5de0f`.

## 1. Project objective

AI Editorial Suite is a modular, human-in-the-loop
system designed to support scientific journal editors
during editorial screening.

The target MVP would identify potential scientific, methodological,
statistical and formal issues before peer review. The implemented
capabilities are listed in Section 2.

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

Scope, methodology and statistics remain NOT_ASSESSED in the deterministic pipeline. The separate experimental OpenAI path includes a trusted-configuration registry, budgeted synthetic-only invocation, execution provenance and offline adjudication. One authorized M001 smoke call demonstrated access and structured output. Revised cache settings and accounting remain unverified live. Controlled production persistence remains future work.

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

Deterministic screening is the default. The optional methodology stage supports a built-in fake provider or an explicitly authorized synthetic request through `ExternalMethodologyService`. Failed optional assessments preserve deterministic findings with PARTIAL status. The ordinary CLI remains deterministic and aggregate-only.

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
from positively identified contradictions. Simulated findings identify their kind. Observed issues require an assessed source reference. Missing-information findings require an assessed source area but may omit a specific pointer. In the screening report, `ScreeningPipeline` changes a no-issues response with incomplete source coverage to INSUFFICIENT_INFORMATION. Benchmark scoring for incomplete assessed-source coverage requires an owner decision before the experiment.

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
provider data-processing conditions. The one-shot M001 entry point defaults to dry-run. The ordinary CLI and UI do not expose live calls. No additional dispatch is approved.

## 11. Scientific evaluation

The following measures are candidates for the target MVP.

- Precision
- Recall
- F1-score
- False-positive rate
- Evidence accuracy
- Repeatability
- Processing time
- Processing cost

The current [scientific benchmark](../scientific_benchmark/README.md) uses synthetic single-block excerpts only, with 20 development cases, 40 test cases and three planned repetitions. Future use of appropriately licensed public documents would require separate authorization. External methodology remains restricted to explicitly authorized synthetic data.

The eight-scenario simulation checks integration contracts. M001 was a separate access check. Neither provides scientific accuracy results. The [validation protocol](SCIENTIFIC_BENCHMARK_VALIDATION_PROTOCOL.md) records approved M08 scoring in evaluator v0.4 and the owner's decision of 2026-12-13 (Variant B).

After the owner completes the reference review, reassessment and reconciliation, exploratory scoring may precede independent review under the protocol. Freeze the benchmark, scoring rules and experimental configuration before test execution. Label results **single-expert exploratory evaluation**. Independent reference review and scientific validation remain mandatory before claiming independently validated performance. All scientific stages are pending. Primary measures and the need for thresholds remain open.

## 12. Testing requirements

- Unit tests must run without API credentials.
- Unit tests must not require internet access.
- External services must be mocked in unit tests.
- Synthetic documents should be generated dynamically.
- Integration tests must be separated from unit tests.
- Scientific evaluation must be reproducible.
- Privacy controls must be explicitly tested.

See the [workflow](../.github/workflows/mvp-tests.yml) for the supported matrix, offline plans, UI checks, branch coverage gate and dependency audits. The [verification baseline](../README.md#verification-baseline) identifies the measured revision.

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
