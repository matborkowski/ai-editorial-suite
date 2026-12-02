# AI Editorial Suite

Experimental Python toolkit for human-in-the-loop pre-desk review of scientific manuscripts. Not production-ready.

## Current MVP

- DOCX ingestion, traceable text blocks and extraction warnings.
- Configurable journal requirements, completeness and structural consistency checks.
- Default-deny privacy policy and authorization before ingestion.
- Independent literal evidence verification against extracted source blocks.
- Structured findings; scope, methodology and statistics are not assessed by the deterministic engine.

External LLM review and legacy language correction are disabled. Reviewer matching is deferred. No automated publication decisions.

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

The MVP tests workflow runs on pushes and pull requests using Windows and Ubuntu with Python 3.11 and 3.14. Each job installs only `requirements-mvp.txt`, runs the regression suite and executes the synthetic demonstration. No API credentials are required. Dependency installation requires network access; the tests and demonstration do not call external model APIs.

## Journal profile

The MVP uses one fictional demonstration journal, **Synthetic Journal of Analytical Science**, configured in `src/editorial_pipeline/config/journal_config.json`. The CLI and synthetic demonstration load the same validated profile. Its scope and author requirements are illustrative, not those of a real journal. The engine remains journal-independent; scope metadata is reserved for future scientific assessment.

## Run

```powershell
python -m examples.demo_deterministic
python main_editorial.py --path samples/synthetic.docx --classification synthetic
```

The CLI supports demo mode only. Unknown and confidential documents are denied. Public documents require appropriate authorization and the explicit --authorized flag. Never misclassify confidential documents as synthetic. The CLI prints aggregate statuses only and does not persist reports. No API credentials are required.

The demonstration generates its own synthetic document. The second command assumes a synthetic file already exists at the indicated path.

## Limitations and next steps

Parser coverage is incomplete. Evidence verification uses exact case-sensitive substring matching within the cited extracted block, overrides incoming verification statuses, and flags missing quotes. Findings without quotes remain subject to human review. Verified evidence is not proof of scientific validity. Scientific LLM assessment, controlled report persistence, benchmark evaluation and user interface remain to be implemented.

See [MVP specification](docs/MVP_SPECIFICATION.md) and [privacy policy](docs/PRIVACY_POLICY.md). The privacy policy does not independently verify declared permissions. Do not process real confidential manuscripts or commit them to this public repository.

## License

MIT — see [LICENSE](LICENSE).
