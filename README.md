# AI Editorial Suite

Experimental Python toolkit for human-in-the-loop pre-desk review of scientific manuscripts. Not production-ready.

## Current MVP

- DOCX ingestion, traceable text blocks and extraction warnings.
- Configurable journal requirements, completeness and structural consistency checks.
- Default-deny privacy policy and authorization before ingestion.
- Independent verification of legacy deterministic text evidence and non-quoting source-location references.
- Structured findings; scope, methodology and statistics are not assessed by the deterministic engine.

An opt-in offline methodology simulation is integrated with the screening pipeline. It uses a versioned request, bounded structured response, a synthetic-only authorization boundary, source validation, an overlap guard and assessment provenance. The fake provider returns predefined responses, not scientific reasoning. An experimental OpenAI Responses API adapter and budgeted synthetic-only service are implemented and tested with mocks. One authorized synthetic API smoke test (M001) was completed on 2026-12-10; default CLI and UI remain offline. All legacy pipeline steps are disabled. Reviewer matching is deferred. No automated publication decisions.

## Installation and tests

Use Python 3.11+ (development has also used Python 3.14).

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements-mvp.txt
python -m pytest -q
```

The existing requirements.txt also lists legacy optional dependencies; they are not needed for the current deterministic CLI.

## Continuous integration

The [MVP workflow](.github/workflows/mvp-tests.yml) runs regression tests, the deterministic demo, the offline methodology simulation and both scientific benchmark plans on Windows and Ubuntu with Python 3.11 and 3.14. Separate jobs cover quality, UI smoke tests and dependency audits. These checks require no model credentials. Dependency installation and audits require network access.

### Development quality checks

Install the development tools separately from the supported MVP dependencies:

```powershell
python -m pip install -r requirements-dev.txt
python -m ruff check src tests examples scientific_benchmark main_editorial.py streamlit_app.py ui_checks
python -m ruff format --check src tests examples scientific_benchmark main_editorial.py streamlit_app.py ui_checks
python -m pytest -q --cov --cov-report=term-missing
```

[pyproject.toml](pyproject.toml) defines Ruff's Python 3.11 target, 88-character line length and the 95% combined statement and branch coverage gate. Coverage includes supported source, the CLI, examples and the scientific benchmark. CI audits the resolved MVP dependencies on Linux with Python 3.11 and the UI dependencies with Python 3.14. These audits cover the resolved environments only.

### Verification baseline

At `4b5de0f`, local Windows checks on Python 3.14.10 passed 1,117 regression tests, three subtests, four UI smoke tests and both Ruff checks. Combined coverage reached 96.54%. The owner reported success for GitHub Actions run #204. These results concern software behavior only.

## Journal profile

The MVP uses one fictional demonstration journal, **Synthetic Journal of Analytical Science**, configured in `src/editorial_pipeline/config/journal_config.json`. The CLI and deterministic Streamlit modes default to the research article profile.
Select **Narrative review** in the sidebar or pass `--profile narrative_review`
to use `src/editorial_pipeline/config/narrative_review.json`. Both require
Introduction, Conclusion, Funding and Conflicts of interest. Only research
articles require Methods, Results and Discussion. An unheaded opening can
still trigger an introduction warning. Other checks remain identical.
Choose either a built-in profile or a custom `--config` file. Record the
selected configuration separately when comparing aggregate CLI summaries.
The narrative profile does not assess systematic review reporting. Its scope and author requirements are illustrative, not those of a real journal. The engine remains journal-independent; scope metadata is reserved for future scientific assessment.

Since engine 0.2.3, `COMP-007` flags a required section when its only
extracted blocks are headings or empty tables. A nonblank paragraph or
table cell counts as content, including a cell containing zero. The check
preserves the original evidence and does not assess scientific adequacy.
An unidentified required section still triggers `COMP-006`.

Journal profiles are immutable after validation, reject unknown fields, and require actual JSON booleans and integer limits. Policy evaluation revalidates the request and profile before authorizing ingestion. Validation does not establish that the profile or its declared permissions are organization-approved.

## Run

```powershell
python -m examples.demo_deterministic
python -m examples.benchmark_methodology
python -m examples.evaluate_benchmark
python -m examples.generate_benchmark
python main_editorial.py --path samples/benchmark/04_table_figure_errors.docx --classification synthetic
```

The CLI supports demo mode only. Unknown and confidential documents are denied. Public documents require appropriate authorization and the explicit --authorized flag. Never misclassify confidential documents as synthetic. The CLI uses an allowlisted aggregate summary (`to_summary()`), not the internal report, and does not persist reports. Extracted manuscript data is excluded from default ingestion-result serialization, but internal reports may still contain sensitive text. Do not serialize the entire pipeline result for a UI or export; the aggregate summary is the intended default presentation boundary. Deterministic reports identify the rules version and canonical journal-profile SHA-256 digest. No API credentials are required.

Spell out long options in full. The CLI rejects abbreviations such as `--a`
and `--author` with exit code 2. Syntax errors omit the supplied values.
Use `--diagnostics` to include counts by rule family. This requires
`--authorized` for both public and synthetic documents. Ordinary synthetic
screening still works without that flag.

The demo and [deterministic regression](docs/SYNTHETIC_BENCHMARK.md) generate temporary documents. The offline methodology simulation checks eight predefined scenarios. The last two commands generate six local synthetic files and screen one of them. Skip generation if the files already exist. The generator refuses to overwrite them.

## Local UI (synthetic documents only)

Install optional dependencies and launch from the repository root:

```powershell
python -m pip install -r requirements-ui.txt
python -m streamlit run streamlit_app.py --server.address 127.0.0.1 --browser.gatherUsageStats false
```

Open http://127.0.0.1:8501 if the browser does not open automatically.
Use the sidebar to check the journal, choose a review mode, select the input
and run the review. The main workspace shows warnings, summary cards and
assessment statuses. Results appear only on the run triggered by the button.
Changing inputs or modes clears the display. Built-in findings are listed
from critical through major and minor to info, preserving order within each
severity. Expand a finding or assessment provenance to inspect details.

Generate sample manuscripts using `python -m examples.generate_benchmark`
(if not already generated). Confirm synthetic classification before upload,
select a DOCX and run screening. Uploaded files display only aggregate results.
Select **Built-in detailed review** to generate one of the six synthetic
fixtures inside the application and inspect severity counts, finding descriptions,
source quotes, verification status and editorial actions. The detailed path
never receives uploaded bytes or user-supplied paths.
It uses a temporary local file and does not provide a report export.
Select **Built-in methodology simulation** for five fixed scenarios, including accepted source references and rejected responses. The UI separates deterministic and simulated counts and shows reported source coverage, finding types, source offsets, provenance and sanitized failure codes. This mode never receives uploads. The eight-scenario technical benchmark checks the integration contract, not model accuracy.

Do not expose the server to other devices or use real manuscripts.
See the privacy policy for upload buffering and residual risks.

Optional UI smoke test: `python -m pytest -q ui_checks/check_streamlit_app.py`.
The MVP dependency set includes the OpenAI SDK; CI has separate UI smoke and
dependency audit jobs.

## Experimental external methodology (synthetic only)

The external service rechecks policy, exact provider/model approval and a shared
SQLite budget before dispatch. The completed first live test was restricted to fixed
synthetic case M001; the separate smoke entry point defaults to dry-run.

```powershell
python -m scientific_benchmark.api_smoke
python -m scientific_benchmark.benchmark_runner --split development
python -m scientific_benchmark.benchmark_runner --split test
```

These commands make zero API calls. The benchmark CLI prints plans only.
For a frozen dataset and an existing shared ledger, the separate
[offline operator preview](docs/SCIENTIFIC_BENCHMARK_RUNBOOK.md#offline-operator-preview)
checks the cumulative plan and saves a private JSON report without dispatch.
The separate [approved local batch launcher](docs/SCIENTIFIC_BENCHMARK_RUNBOOK.md#approved-local-batch-launcher)
requires current authorization, the original approved plan pin and an explicit
starting count and batch limit. It rechecks the plan and budget before using
the shared service; it is not enabled in CI or the UI.
The [preflight configuration](docs/API_PREFLIGHT_CONFIGURATION.md) records the historical M001 result. Explicit cache options and [cache-aware accounting](docs/API_BUDGET_CONTROL.md) have offline tests only. Further paid calls require a fresh review and explicit owner approval of scope and estimated cost.

## Scientific benchmark readiness

The [scientific benchmark](scientific_benchmark/README.md) contains 20 development and 40 test excerpts. The offline integration tests cover a mocked provider, v3 checkpoint creation, human review records and evaluator v0.5. Adjudication can also read compatible v2 checkpoints. Evaluator v0.5 preserves the original assessment status and distinguishes inconclusive outcomes from clean negatives and technical failures.

Technical checks and the M001 smoke call establish no scientific performance.
On 2026-12-13 the owner approved [Variant B](docs/SCIENTIFIC_BENCHMARK_VALIDATION_PROTOCOL.md#owner-decision-of-2026-12-13-variant-b).
After complete owner reference review, reassessment and reconciliation,
exploratory scoring may precede independent review. M09 requires full declared source coverage for clean negatives. Follow the [benchmark prerequisites](scientific_benchmark/README.md#readiness-and-remaining-prerequisites)
and freeze the benchmark, scoring rules and experimental
configuration before test execution.

Label results **single-expert exploratory evaluation**. Independent reference
review and independent scientific validation remain necessary for any claim
of independently validated performance. Reference review, evaluation and
validation are pending. Variant B grants no live API authorization.

## Limitations and next steps

DOCX ingestion checks a bounded file snapshot before parsing: 25 MiB input, 100 MiB total declared uncompressed size, 32 MiB per archive member and 2,048 archive members. Duplicate names, encrypted members and compression other than stored/deflate are rejected. These archive checks are not a full sandbox or a guarantee of bounded parser memory/CPU.

In front matter, the DOCX parser accepts explicit article and manuscript title styles and numbered template styles such as `Press_1.2_title`. A custom title can inherit a Word outline level. The first eligible title wins, including the existing fallback to a Normal paragraph. Other custom styles may remain unidentified.

If no title was found, a narrow fallback checks the first three paragraphs for an article-type label followed by a title candidate and a comma-separated author list sharing an author-name style. The candidate must pass conservative text checks. When both sizes are known, the dominant title size must exceed the author size by at least 20%. If author letters have no local size, the parser requires at least two numeric superscript markers before consulting the document default (in half-points). When that default is absent, it requires uniform direct formatting of at least 16 pt on the title letters instead. These are heuristic thresholds. The parser does not render Word layout. Inferred titles carry a warning and require manual verification.

An unnumbered administrative label followed by a colon and a value in the same paragraph (for example, `Funding: No external funding.`) contributes the value to its section. The original paragraph remains available as evidence outside the methodology context. Plain inline declarations apply to one paragraph only. Word outline levels still govern subsequent text. Both board review and consent statements use the existing ethics section, with separate source blocks. Inline detection skips references and supplementary materials.

In body paragraphs, a Word Symbol glyph (w:sym, font Symbol, code F02D) separating numeric endpoints directly after a table or figure reference label is represented as a hyphen in extracted text and evidence. This does not rewrite the DOCX or split ordinary numbers. Other symbol fonts and codes retain the default extraction behavior.

Figure captions may use a period after the full label (`Figure. 12. Example`). A single panel letter attached to a figure number (`Fig. 14A and B`) counts as a reference to the parent figure. Screening does not verify individual panels. Matching preserves the original label and reference text.

Outside the abstract and keywords, a numbered figure or table caption with a separator and content can override a Word outline level without changing the current section. Bare labels and apparent numeric ranges do not trigger this override.

Section recognition uses known English headings and Word outline levels, including inherited heading styles. Unknown main sections and their descendants remain unassigned (with an extraction warning) until a recognized heading at the appropriate level is encountered. Recognized scientific subsections remain in their parent; recognized administrative subsections are excluded from methodology context. Abstract and keyword metadata cannot reopen front matter after a body or unknown structural heading. Unknown headings without structural metadata can still be missed. Classification remains heuristic, not a confidentiality guarantee.

Metadata evidence excerpts are bounded to 240 characters and all deterministic evidence starts unverified until the independent verifier runs. Consistency evidence still retains source paragraphs for traceability. The engine version must be updated when screening behavior changes.

Parser coverage is incomplete. Legacy deterministic evidence verification uses exact case-sensitive substring matching within the cited extracted block and overrides incoming verification statuses. Simulated methodology findings use block identifiers and character offsets rather than a quotation field. Observed issues require a reference within an assessed block; missing-information findings may omit a specific reference but require an assessed source area. Incomplete coverage downgrades a no-issues response to insufficient information. The output guard rejects contiguous overlap of at least 80 normalized alphanumeric characters; short disclosures, paraphrases and encoded text may pass. It is not a data-loss prevention system. A verified source location confirms only that the location exists; it does not establish scientific validity. All findings require human review. Live scientific LLM assessment and benchmark validation remain pending; controlled production report persistence is not implemented. A local synthetic-only UI is available, with aggregate uploads and detailed built-in fixture reviews.

See [MVP specification](docs/MVP_SPECIFICATION.md), [privacy policy](docs/PRIVACY_POLICY.md), [LLM integration design](docs/LLM_INTEGRATION_DESIGN.md) and [LLM methodology PR checklist](docs/PR_CHECKLIST_LLM_METHODOLOGY.md). The privacy policy does not independently verify declared permissions. Do not process real confidential manuscripts or commit them to this public repository.


## Real-document feasibility pilot

A separate [real-document pilot protocol](docs/REAL_DOCUMENT_PILOT_PROTOCOL.md)
registers an authorized public research preprint, its version of record and a
review article for local deterministic CLI screening. The pilot is separate
from the frozen synthetic benchmark; no real-document LLM processing is approved.

## License

MIT — see [LICENSE](LICENSE).
