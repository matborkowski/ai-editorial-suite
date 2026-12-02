# AI Editorial Suite
## Pre-Desk Review MVP Specification

Version: 0.2.1
Status: Draft
Date: 2026-12-02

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

### Included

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

The system uses a hybrid approach combining
deterministic rules and language models.

## 5. Core data models

- JournalConfig
- ManuscriptData
- TextBlock
- Finding
- Evidence
- ScreeningReport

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
from positively identified contradictions.

## 9. Privacy and security

- Demo mode is the default operating mode.
- External API access is disabled by default.
- Confidential documents require explicit authorization.
- Local processing must respect journal policy.
- Manuscript content must not be logged by default.
- Manuscript content is treated as untrusted input.
- API credentials must not be stored in source code.
- Confidential documents and generated reports
  must not be committed to version control.
- Reports require controlled storage and retention.

## 10. Processing modes

### Demo mode

Synthetic or appropriately licensed public documents.
No external API calls by default.

### Local mode

Local document processing and local language models.
Subject to institutional and journal authorization.

### API mode

External language model processing.
Requires explicit authorization and appropriate
provider data-processing conditions.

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

## 12. Testing requirements

- Unit tests must run without API credentials.
- Unit tests must not require internet access.
- External services must be mocked in unit tests.
- Synthetic documents should be generated dynamically.
- Integration tests must be separated from unit tests.
- Scientific evaluation must be reproducible.
- Privacy controls must be explicitly tested.

## 13. Definition of done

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

All generated findings require human verification.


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
