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

The MVP tests workflow runs on pushes and pull requests using Windows and Ubuntu with Python 3.11 and 3.14. Each matrix test job installs only `requirements-mvp.txt`, runs the regression suite and executes the synthetic demonstration. Separate quality and dependency-audit jobs enforce the additional checks below. No API credentials are required. Dependency installation requires network access; the tests and demonstration do not call external model APIs.

### Development quality checks

Install the development tools separately from the supported MVP dependencies:

```powershell
python -m pip install -r requirements-dev.txt
python -m ruff check src tests examples scientific_benchmark main_editorial.py streamlit_app.py ui_checks
python -m ruff format --check src tests examples main_editorial.py streamlit_app.py ui_checks
python -m pytest -q --cov --cov-report=term-missing
```

Ruff targets Python 3.11 and uses an 88-character line length. CI blocks on Ruff lint (E4, E7, E9, F and I) and formatting differences. The [verified baseline at b553e33](https://github.com/matborkowski/ai-editorial-suite/actions/runs/47169981202) passed all six CI jobs: 608 tests, 50 files formatted, 97.46% combined statement/branch coverage, and no known vulnerabilities reported by the scoped dependency audit. The retired standalone reviewer store, old models and old DOCX parser are outside the lint and coverage scope. Disabled pipeline steps remain in scope. Coverage includes branch coverage for supported source, CLI and example code, with a 95% minimum combined statement/branch coverage threshold (initial measured baseline: 97.5% on Linux/Python 3.11). Ruff is pinned to the baseline version for consistent formatting.

A separate CI job uses pip-audit to check the resolved MVP dependency set for known vulnerabilities. It requires network access and fails on audit errors or known vulnerabilities. This audit resolves the requirements on Linux/Python 3.11; it is not a lockfile, a cross-platform audit or a complete security assessment. No manuscript data is used for these checks.

Verified pre-review baseline: [df40c32](https://github.com/matborkowski/ai-editorial-suite/actions/runs/47674900966), 2026-12-06: 774 regression tests, four UI smoke tests, eight successful CI jobs and 97.70% scoped combined statement/branch coverage. Post-review changes require fresh verification.

## Journal profile

The MVP uses one fictional demonstration journal, **Synthetic Journal of Analytical Science**, configured in `src/editorial_pipeline/config/journal_config.json`. The CLI and synthetic demonstration load the same validated profile. Its scope and author requirements are illustrative, not those of a real journal. The engine remains journal-independent; scope metadata is reserved for future scientific assessment.

Journal profiles are immutable after validation, reject unknown fields, and require actual JSON booleans and integer limits. Policy evaluation revalidates the request and profile before authorizing ingestion. Validation does not establish that the profile or its declared permissions are organization-approved.

## Run

```powershell
python -m examples.demo_deterministic
python -m examples.benchmark_methodology
python main_editorial.py --path samples/synthetic.docx --classification synthetic
```

The CLI supports demo mode only. Unknown and confidential documents are denied. Public documents require appropriate authorization and the explicit --authorized flag. Never misclassify confidential documents as synthetic. The CLI uses an allowlisted aggregate summary (`to_summary()`), not the internal report, and does not persist reports. Extracted manuscript data is excluded from default ingestion-result serialization, but internal reports may still contain sensitive text. Do not serialize the entire pipeline result for a UI or export; the aggregate summary is the intended default presentation boundary. Deterministic reports identify the rules version and canonical journal-profile SHA-256 digest. No API credentials are required.

The demonstration generates its own synthetic document. The second command assumes a synthetic file already exists at the indicated path.

## Local UI (synthetic documents only)

Install optional dependencies and launch from the repository root:

```powershell
python -m pip install -r requirements-ui.txt
python -m streamlit run streamlit_app.py --server.address 127.0.0.1 --browser.gatherUsageStats false
```

Open http://127.0.0.1:8501 if the browser does not open automatically.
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

These commands make zero API calls. Do not enable live execution until final
review, CI, account/model access and pricing have been confirmed. See
[API preflight configuration](docs/API_PREFLIGHT_CONFIGURATION.md),
[budget controls](docs/API_BUDGET_CONTROL.md) and
[scientific benchmark](scientific_benchmark/README.md).
The benchmark has 60 synthetic excerpts and requires human adjudication;
no scientific accuracy results are claimed.

CR-02 local verification at `a04f68b` (2026-12-10): 1036 regression tests, four UI tests and Ruff passed. Local verification at `016439d` confirmed 1036 regression tests, four UI tests, 95.96% combined coverage and zero reported warnings. Final CI verification remains pending.

Local preflight baseline at `b131a98` (2026-12-08): 934 tests passed,
95.76% combined coverage; subsequent formatting and ignore-rule changes
require final CI verification.

## Limitations and next steps

DOCX ingestion checks a bounded file snapshot before parsing: 25 MiB input, 100 MiB total declared uncompressed size, 32 MiB per archive member and 2,048 archive members. Duplicate names, encrypted members and compression other than stored/deflate are rejected. These archive checks are not a full sandbox or a guarantee of bounded parser memory/CPU.

Section recognition uses known English headings and Word outline levels, including inherited heading styles. Unknown main sections and their descendants remain unassigned (with an extraction warning) until a recognized heading at the appropriate level is encountered. Recognized scientific subsections remain in their parent; recognized administrative subsections are excluded from methodology context. Abstract and keyword metadata cannot reopen front matter after a body or unknown structural heading. Unknown headings without structural metadata can still be missed. Classification remains heuristic, not a confidentiality guarantee.

Metadata evidence excerpts are bounded to 240 characters and all deterministic evidence starts unverified until the independent verifier runs. Consistency evidence still retains source paragraphs for traceability. The engine version must be updated when screening behavior changes.

Parser coverage is incomplete. Legacy deterministic evidence verification uses exact case-sensitive substring matching within the cited extracted block and overrides incoming verification statuses. Simulated methodology findings use block identifiers and character offsets rather than a quotation field. Observed issues require a reference within an assessed block; missing-information findings may omit a specific reference but require an assessed source area. Incomplete coverage downgrades a no-issues response to insufficient information. The output guard rejects contiguous overlap of at least 80 normalized alphanumeric characters; short disclosures, paraphrases and encoded text may pass. It is not a data-loss prevention system. A verified source location confirms only that the location exists; it does not establish scientific validity. All findings require human review. Live scientific LLM assessment and benchmark validation remain pending; controlled production report persistence is not implemented. A local synthetic-only UI is available, with aggregate uploads and detailed built-in fixture reviews.

See [MVP specification](docs/MVP_SPECIFICATION.md), [privacy policy](docs/PRIVACY_POLICY.md), [LLM integration design](docs/LLM_INTEGRATION_DESIGN.md) and [LLM methodology PR checklist](docs/PR_CHECKLIST_LLM_METHODOLOGY.md). The privacy policy does not independently verify declared permissions. Do not process real confidential manuscripts or commit them to this public repository.

## License

MIT — see [LICENSE](LICENSE).
