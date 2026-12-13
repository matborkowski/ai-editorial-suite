# AGENTS.md

## 1. Project scope and ownership

AI Editorial Suite (AES) is an experimental, human-in-the-loop
Python toolkit supporting pre-desk review of scientific manuscripts.

AES assists editorial screening. It must never make autonomous
publication decisions or replace expert scientific judgment.

This is an individually developed project. The project owner is
the domain expert and final decision-maker.

Owner review may establish domain acceptance of a change.
It does not constitute independent scientific validation.
Preserve independent reference review and scientific validation for
formal independent evaluation, even when additional reviewers are
unavailable. Section 6 defines the approved exploratory pathway.

The current MVP includes deterministic DOCX screening, structured
findings, evidence verification, an optional local UI, offline
methodology simulation and experimental synthetic-only OpenAI
integration.

Scientific performance remains unvalidated. Production deployment
and confidential manuscript processing are not approved.

Use `README.md` for current functionality and
`docs/MVP_SPECIFICATION.md` for target scope. Distinguish planned
features from implemented capabilities.

Do not expand the MVP, reactivate legacy pipeline steps or introduce
reviewer matching without explicit owner approval.

## 2. Architectural boundaries

Preserve the existing separation of responsibilities:

- `src/ingestion/` — DOCX extraction and block classification.
- `SecurePipeline` — authorization and controlled ingestion.
- `ScreeningPipeline` — screening orchestration.
- `screening/` — deterministic rules, evidence verification,
  methodology assessment and provider integration.
- `privacy_policy.py` — processing authorization.
- `journal_config.py` — validated journal requirements.
- `ui_adapter.py` — presentation boundary.
- `scientific_benchmark/` — scientific evaluation infrastructure.

Preserve the following invariants:

- Authorize processing before reading manuscript content.
- Use the supported DOCX parser in `docx_parser_v2.py`.
- Keep journal-specific requirements configurable.
- Keep deterministic screening independent of external providers.
- Preserve independent evidence verification.
- Keep provider-specific SDK code behind the provider abstraction.
- Keep authorization, budget accounting and provider invocation
  responsibilities separate.
- Never bypass application services from the CLI, UI or benchmarks.
- Preserve deterministic findings when optional methodology
  assessment fails.
- Preserve partial-processing, insufficient-information and
  not-assessed states.
- Preserve structured reports, extraction warnings and provenance.

The deterministic engine does not assess scientific scope,
methodology or statistics. Offline simulation uses predefined
responses and provides no evidence of scientific reasoning.

Obtain owner approval before changing architectural boundaries,
scientific assumptions or established data contracts.

## 3. Implementation and documentation

Follow existing repository conventions and `pyproject.toml`.

- Preserve compatibility with supported Python versions.
- Use explicit types for important interfaces and data contracts.
- Preserve strict Pydantic validation and immutability at trust
  boundaries.
- Revalidate potentially unchecked models at authorization
  boundaries.
- Preserve bounded inputs, outputs and resource usage.
- Use sanitized exceptions and deterministic resource cleanup.
- Use `Decimal` for monetary calculations.
- Avoid unrelated refactoring and unnecessary dependencies.
- Obtain approval before adding runtime dependencies.
- Document intentional behavioral or compatibility changes.

Use the appropriate dependency set:

- `requirements-mvp.txt` for core functionality and regression tests.
- `requirements-dev.txt` for development quality checks.
- `requirements-ui.txt` for optional UI functionality.

The original `requirements.txt` includes legacy dependencies.

Update relevant documentation when behavior, configuration,
limitations or evaluation procedures change. Keep variable
parameters in their authoritative configuration or documentation.

When documentation conflicts with implementation, report the
discrepancy and verify current behavior against code, tests and CI.
Preserve the stricter applicable safety boundary. Historical
baselines and design proposals do not authorize new functionality.

## 4. Testing and continuous integration

Use pytest and Ruff. Follow `pyproject.toml` and
`.github/workflows/mvp-tests.yml` for current settings, coverage
requirements, supported environments and CI commands.

Run applicable checks from the repository root.

### Regression and offline integration

```powershell
python -m pytest -q
python -m examples.demo_deterministic
python -m examples.benchmark_methodology
python -m scientific_benchmark.benchmark_runner --split development
python -m scientific_benchmark.benchmark_runner --split test
```

The benchmark runner CLI commands above are offline plans.

### Quality checks

```powershell
python -m ruff check src tests examples scientific_benchmark main_editorial.py streamlit_app.py ui_checks
python -m ruff format --check src tests examples scientific_benchmark main_editorial.py streamlit_app.py ui_checks
python -m pytest -q --cov --cov-report=term-missing
```

### UI checks

```powershell
python -m pytest -q ui_checks/check_streamlit_app.py
```

Run UI checks for changes affecting the UI or its shared contracts.

Preserve the existing CI matrix, branch-enabled coverage gate,
dependency audits, offline checks and restricted workflow
permissions.

- Add regression tests for fixes and tests for new behavior.
- Cover relevant denial, failure, boundary and resource-limit cases.
- Use synthetic fixtures, mocked providers and isolated temporary
  storage.
- Never use real credentials, production ledgers or live model
  requests in automated tests or CI.
- Never weaken tests, lower coverage thresholds or introduce
  unjustified exclusions to obtain passing results.
- Investigate unexpected changes in coverage and test outcomes.

Run focused tests during development and applicable full checks
before recommending integration.

## 5. Scientific integrity and evidence

All findings require human verification.

- Distinguish observations, interpretations and missing information.
- Absence of reported information does not establish that a
  procedure was omitted.
- Preserve uncertainty, extraction limitations and source coverage.
- Never fabricate evidence, measurements, references or results.
- Never interpret an unassessed category as having no issues.
- Schema compliance and valid source locations do not establish
  scientific correctness.

Deterministic evidence must start unverified and undergo independent
verification against extracted content.

Update `DETERMINISTIC_ENGINE_VERSION` when deterministic screening
behavior changes. Preserve the journal configuration digest and
report provenance.

For methodology assessments:

- Use explicitly selected, bounded source blocks.
- Preserve exclusions for unassigned and administrative content.
- Validate source identifiers and offsets against supplied context.
- Preserve application-controlled finding identifiers, categories
  and verification status.
- Preserve assessed-source coverage and incomplete-coverage handling.
- Version changes to prompts and response contracts.
- Maintain the existing non-quoting methodology evidence contract.

Substantive changes to scientific rules, severity criteria or
reference annotations require owner review.

## 6. Benchmarks and scientific evaluation

Keep the three evaluation purposes distinct.

### Deterministic regression

See `docs/SYNTHETIC_BENCHMARK.md`.

```powershell
python -m examples.evaluate_benchmark
```

Review expected annotations when rules or journal requirements
change. Never derive expected findings automatically from the
implementation under evaluation.

Regression agreement does not establish scientific validity.

### Offline methodology simulation

`examples.benchmark_methodology` checks integration contracts,
including accepted and rejected responses. It does not measure
model accuracy.

### Scientific benchmark

Follow `scientific_benchmark/README.md`, `scientific_benchmark/REVIEW.md`
and the [validation protocol](docs/SCIENTIFIC_BENCHMARK_VALIDATION_PROTOCOL.md).

On 2026-12-13 the owner approved Variant B. Single-expert exploratory
evaluation may precede independent reference review and scientific
validation. Technical verification alone cannot establish reference
quality or scientific performance.

- Require the owner's scientific review of every reference and the
  protocol's intra-reviewer consistency assessment. Reassess selected
  cases at least seven days later without access to earlier decisions.
- Document and resolve all discrepancies before freezing the dataset.
- Obtain the owner's decision on scoring incomplete assessed-source
  coverage before the experiment. Do not infer this rule from M08.
- Freeze the benchmark, scoring rules and experimental configuration
  before test execution.
- Label all exploratory results **single-expert exploratory evaluation**.
  This methodological approval authorizes no live API calls.

For both exploratory and independent evaluation, apply these safeguards.

- Keep development and test splits separate.
- Never analyze test-set reference answers during prompt
  development or optimization.
- Never tune prompts, model selection, generation settings or
  evaluation criteria using the test split.
- Never include reference labels, `scientific_benchmark/ground_truth.json`,
  adjudication notes or expected answers in provider requests.
- Never modify cases, labels or scoring rules to improve results.
- Freeze and version the holdout before formal evaluation.
- Document prior exposure to test cases and limitations of blinding.
- Preserve original findings during human adjudication.
- Distinguish target detection, classification errors and additional
  valid findings.
- Report invalid outputs, provider failures and unexecuted runs
  separately.
- Preserve undefined metrics and documented denominator rules.
- Treat repeated assessments of the same case as correlated
  observations.

Record sufficient experiment metadata to reproduce the evaluation,
including code and dataset versions, model identifiers, prompts,
schemas, generation settings, cache policy and pricing assumptions.

Owner-only adjudication must be identified as single-expert review.
It cannot satisfy an independent validation requirement.

Require independent review of all references before formal independent
scoring. Do not claim independently validated scientific performance
until both independent reference review and independent scientific
validation meet all documented requirements.

## 7. Privacy and security

Follow `docs/PRIVACY_POLICY.md`. Preserve default-deny behavior.

Current processing boundaries:

- CLI — synthetic and appropriately authorized public documents
  in demo mode.
- Local UI — synthetic documents only.
- External methodology — explicitly authorized synthetic data only.
- Confidential and unknown manuscripts — no approved processing.

Policy models representing future scenarios do not authorize
their deployment. Public availability alone does not establish
processing permission.

- Never read, search for or disclose secrets or credentials
  without explicit owner approval.
- Preserve DOCX archive checks and resource limits.
- Treat manuscript content and provider output as untrusted.
- Preserve data minimization and prompt separation.
- Never expose credentials, manuscript content, prompts or raw
  provider responses through logs or error messages.
- Use allowlisted aggregate summaries for ordinary CLI output and
  uploaded UI documents.
- Keep detailed built-in synthetic reviews isolated from uploads.
- Do not introduce uncontrolled report persistence or exports.
- Keep private ledgers, checkpoints, attempt markers, adjudication
  records and generated reports outside version control.
- Preserve `.gitignore` protections.

Output guards, archive checks and provider storage settings do not
guarantee confidentiality.

## 8. OpenAI integration and financial controls

Follow:

- `docs/LLM_INTEGRATION_DESIGN.md`
- `docs/OPENAI_PROVIDER.md`
- `docs/PROVIDER_REGISTRY.md`
- `docs/API_PREFLIGHT_CONFIGURATION.md`
- `docs/API_BUDGET_CONTROL.md`

Default to offline execution and mocked providers.

Every paid API experiment requires explicit, current owner approval
covering its scope and estimated cost. Previous authorization,
available credentials and an existing budget do not authorize
additional requests.

Before approved live execution, verify applicable review gates,
model access, pricing, exchange-rate assumptions, call limits,
remaining budget and estimated maximum cost.

Never enable live execution to debug automated tests.

### Provider controls

- Route live assessments through `ExternalMethodologyService`.
- Never invoke the low-level adapter directly for live work.
- Preserve exact provider, model and classification authorization
  through a trusted `ProviderRegistry`.
- Revalidate processing and journal permissions before dispatch.
- Preserve structured outputs, token limits, finite timeouts,
  explicit execution settings and disabled automatic retries.
- Preserve response validation, output safeguards and execution
  metadata.
- Review scientific comparability, privacy and cost implications
  before changing experimental settings.

### Budget controls

- Use the shared persistent SQLite budget ledger.
- Preserve transactional reservations and financial integrity
  checks.
- Reserve conservative input and maximum output costs.
- Persist dispatch intent and recheck the budget before transfer.
- Preserve the single-active-dispatch restriction.
- Settle known usage before scientific output validation,
  including rejected and incomplete responses.
- Preserve cache accounting and avoid double-charging reasoning
  tokens.
- Keep unavailable usage details unknown.
- Retain the full reservation when billing is uncertain.
- Block further dispatch when reconciliation is required.
- Never release a reservation solely because of a timeout.
- Never automatically retry failed or uncertain paid requests.
- Never reset or manipulate ledgers, checkpoints, pricing safeguards
  or attempt markers to bypass controls.

Use the documented configuration for current budget parameters.
The software budget cannot guarantee the final provider invoice.

## 9. Git and GitHub

- Inspect the current branch and working tree before editing.
- Preserve unrelated owner changes.
- Keep changes focused and review the final diff.
- Obtain explicit owner approval before creating or switching
  branches, committing, pushing, opening pull requests or merging.
- Never rewrite shared history, discard local changes or bypass
  repository protections without explicit authorization.
- Exclude private and generated artifacts from commits.
- Verify intended base and head revisions before recommending
  a merge.

Pull requests should describe scope, verification, scientific
implications, privacy and cost effects, and residual risks.

Use `docs/PR_CHECKLIST_LLM_METHODOLOGY.md` as review guidance,
accounting for its historical baseline.

## 10. Acceptance criteria

A change is ready for integration when applicable requirements
are satisfied:

- Requested behavior is implemented without unintended regressions.
- Architectural boundaries and supported interfaces are preserved.
- Relevant tests, Ruff checks, coverage gates, UI checks and CI
  jobs pass.
- Scientific evidence, limitations and provenance remain traceable.
- Benchmark integrity and validation requirements are preserved.
- Privacy, authorization and financial safeguards remain effective.
- Relevant documentation is current.
- The final diff contains only intended changes.
- Required owner decisions have been obtained.

Report actual verification results, affected files, outstanding
checks and residual risks. Associate measurements with the relevant
revision or working-tree state.

For API-related work, explicitly report live execution and any
incurred or uncertain costs.

Never claim remote CI success from local results or declare a
change fully verified while required checks remain incomplete.
