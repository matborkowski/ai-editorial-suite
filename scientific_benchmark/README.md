# AES scientific methodology benchmark — draft v0.6 (M10 retained set)

59 of the original 60 synthetic English-language excerpts remain eligible.

- development_cases.json: 19 cases (10 observed issues, 4 missing-information cases, 5 no-issue controls).
- test_cases.json: 40 cases (20 observed issues, 10 missing-information cases, 10 no-issue controls).
- ground_truth.json: separate draft reference labels and rationales. Never include these in provider requests.

M10 exclusion (2027-01-01): M017 was removed from development without
replacement because the wording allowed competing interpretations of
sample preparation. The test set is unchanged. The original source and
reference remain in revision 3ba7e74. Preserve historical review records.
Generate a new manifest and plan before execution. Earlier pins and
checkpoints do not apply to the retained set. Final approval is pending.

Each case contains one local source block. Block IDs are local to a case.
The runner converts the fixture into an assessment context and validates
the request. The reference concerns the target methodological issue.
`no_issue` is a reference label. Missing-information pointers identify the
assessed area and cannot establish that a procedure was omitted.

## Private output files

Use an existing private directory outside the AES checkout and all other
Git working trees, for example `$HOME/.aes-private`. The benchmark checks
both the requested and resolved locations, including parent directories
with a `.git` file or directory. A Git ignore rule does not grant permission.
Do not use a symbolic link as the destination file.

Use a new filename for each agreement, adjudication, evaluator, report
or manifest output. These commands create files exclusively. Checkpoints
and their guards still use atomic replacement during an approved run.
If a temporary file remains, stop and follow the
[recovery procedure](../docs/SCIENTIFIC_BENCHMARK_RUNBOOK.md).
These checks assume a trusted local directory. They cannot control shell
redirection, so use the evaluator's `--output` option to save a report.

## Readiness and remaining prerequisites

| Stage | Status on 2026-12-13 |
|---|---|
| Technical verification | Offline tests at `4b5de0f` cover mocked dispatch, v3 checkpoint creation, v2/v3 review and evaluator v0.4. |
| Synthetic smoke | One authorized M001 call on 2026-12-10 demonstrated access and structured output. It is separate from the benchmark. |
| Single-expert reference review | The owner's review of all 60 cases and the consistency assessment are pending. |
| Single-expert exploratory evaluation | Variant B is approved. Freezing, execution, response adjudication and scoring are pending. |
| Independent scientific validation | Independent reference review and scientific validation are pending. |

On 2026-12-13 the owner approved [Variant B](../docs/SCIENTIFIC_BENCHMARK_VALIDATION_PROTOCOL.md#owner-decision-of-2026-12-13-variant-b).
Exploratory scoring may precede independent reference review and scientific
validation under the following conditions. The runner and evaluator cannot
certify that reviewers have met these [requirements](../AGENTS.md).

1. Document prior exposure. The owner must review every case, adapted input,
   label, evidence location and rationale. Decide reassessment coverage and
   selection (M01–M02). Reassess selected cases at least seven days after
   their first assessment without access to earlier decisions.
2. Document and resolve every discrepancy before freezing the dataset.
   Decide how to handle exclusions and replacements (M03–M04). Follow
   the protocol's SHA-256 manifest and review completion requirements.
3. Specify outcomes, uncertainty reporting and whether thresholds are needed
   (M05-M07). M08 and M09 coverage rules are approved.
   Freeze the benchmark, scoring rules and experimental configuration
   before test execution. Never tune on the test split.
4. Verify final review and CI for the experiment revision, the
   [preflight requirements](../docs/API_PREFLIGHT_CONFIGURATION.md),
   shared budget, limits and maximum cost. Obtain fresh owner approval for
   each paid experiment. No further live execution is currently authorized.

After execution, adjudicate each finding against the excerpt and reference.
Identify owner-only adjudication as single-expert review. Label every
exploratory result **single-expert exploratory evaluation**.

For formal independent scoring, first obtain independent review of all
references and verify the frozen holdout. Claims of independently validated
scientific performance require both independent reference review and
independent scientific validation. Exploratory results cannot replace either.

Single-block excerpts do not test long-document coverage, cross-block references or full manuscript assessment.

AI-assisted scientific review: all 60 excerpts inspected; nine flagged and revised (M007, M012, M028, M031, M037, M038, M039, M040, M057). No labels or splits changed. Independent human review remains pending. Score target-issue detection separately from classification and additional valid findings; missing-information claims apply only to supplied material. Invalid provider outputs must be counted separately and not silently excluded. No API calls were used for this fixture-review stage. Do not treat the current holdout as independently blinded to its designers.

## Offline evaluator — v0.5

`evaluation.py` consumes a human-adjudicated record for every planned case/run. It does not call an API or compare free-text findings automatically. Start with the records template for the selected split. `not_run` is an explicit placeholder, not a negative result. Do not mix development and test runs. A completed record has this shape (illustrative only):

```json
{"case_id":"demo","run":1,"source_coverage":"full","status":"completed","assessment_status":"issues_detected","schema_valid":true,"source_locations_valid":true,"fabricated_data":false,"adjudicated":true,"findings":[{"kind":"observed_issue","outcome":"correct_detection"}]}
```

Each finding must be adjudicated against the reference and the excerpt. Use `correct_detection` for a semantic match and correct class, `incorrect_classification` for a match with wrong class, `false_positive` for an unsupported or redundant finding (document duplication in reviewer notes), or `additional_valid_issue` for a distinct justified finding outside the reference target. Preserve every original finding in adjudication; assign at most one target match per run and classify redundant findings consistently with reviewer notes. No exact string matching. Maintain separate reviewer notes and raw response IDs; never provide the reference to the evaluated model. A missed target is calculated, not entered as a finding. Technical flags should be recorded from raw responses before output rejection when assessable; null/absent means unknown, not pass. `invalid_output` and `provider_error` cannot carry scored findings. Technical fabrication flag requires human assessment; its rate measures fabrication, not success. Source range validity is not semantic evidence validity.

### Assessment status and historical records

`status` describes execution and review. `assessment_status` preserves the
original response status. The adjudicator must keep this field unchanged,
including null when no response exists. A response rejected as `invalid_output`
retains its original status if available but contributes no scored findings.

Evaluator v0.5 rejects completed records with missing, null or unknown
`assessment_status`. Regenerate the draft from the original v2 or v3
checkpoint, verify the decisions against the original findings and finalize
again. Without the original status, leave the result unscored. Never infer
it from an empty finding list. Older noncompleted records and unexecuted
templates can omit the field. Keep v0.3 reports separate from v0.4 results.

### M09 declared source coverage

Regenerate older completed records from the original checkpoint. Keep prior
reports separate. The reviewer cannot change source_coverage. Adjudication
compares assessed_block_ids with the supplied block IDs. Full equality yields
full, a nonempty proper subset yields partial, and an empty set yields none.
Missing declarations default to an empty set in the response schema.
These labels describe the model's declaration, not reading quality.

For completed runs, source_coverage_counts reports all three levels.
incomplete_coverage_rate divides partial plus none by all completed runs.
The M08 status rate remains separate. With incomplete coverage, retain a
positive target match or negative false alarm. Otherwise assign IN, including
when the model declares no issues. Never award a clean negative in that case.

### Outcomes and denominators

Reports include `evaluator_version` and `assessment_status_counts` for completed
runs. Under [M08](../docs/SCIENTIFIC_BENCHMARK_VALIDATION_PROTOCOL.md),
`insufficient_information`, `not_assessed` and `not_applicable` count toward
`inconclusive_assessment_rate` over all completed runs. Only
`insufficient_information` among these three can carry findings.

- A positive target match retains its adjudicated class. Without a match,
  count an inconclusive outcome (`IN`) in `inconclusive_positive` or a conclusive
  miss in `missed_issue`. Both reduce completed and end-to-end recall.
- On a negative case, any false alarm takes precedence and increments
  `negative_false_alarm_runs` once. Otherwise an inconclusive assessment or incomplete coverage
  increments `inconclusive_negative` (`IN`). Only the remainder are clean
  negatives. Additional valid findings do not count as alarms.
- `specificity_completed` divides clean negatives by clean negatives plus
  negative runs with alarms. `clean_negative_rate_all_planned` uses every
  planned negative run. Individual false positives still affect precision.
- Completed recall uses completed positive runs. End-to-end recall uses
  all planned positive runs, including invalid, failed and unexecuted runs.
  Detection credits either matching class. Strict recall requires the right class.
- The target outcome matrix and repeat agreement use the resolved target
  outcome, including `IN`. Agreement requires identical outcomes across all
  repetitions of a fully completed case. Zero denominators yield null.

From the repository root, check the evaluator and print an offline template report.
By default the CLI loads the combined reference file before filtering by split.
For isolated development work, use `--truth` with a separate development-only
reference file. Never inspect test answers during development.

```powershell
python -m pytest -q tests/test_scientific_evaluation.py
python -m scientific_benchmark.evaluation --split development --records scientific_benchmark/development_records_template.json --repeats 3
```

The template represents unexecuted runs. It checks report construction only.
Strict metrics penalize an incorrect classification as both FP and FN.
Repeated assessments are correlated. The default CLI reports point
estimates. Use `--bootstrap` for M16 case-level intervals. No performance
threshold or automatic semantic evidence verification is provided.
It reports the number of human-verified references without enforcing a
review gate. Keep reference answers out of provider requests.

## AES integration draft v0.6

The benchmark draft, checkpoint format and evaluator have separate versions.
Evaluator v0.4 changes inconclusive assessment handling without changing the
reference classes or checkpoint format.

From the repository root:

```powershell
python -m scientific_benchmark.benchmark_runner --split development
python -m scientific_benchmark.benchmark_runner --split test
python -m pytest -q tests/test_scientific_evaluation.py tests/test_scientific_adjudication.py tests/test_scientific_benchmark_runner.py
python -m ruff check src tests examples scientific_benchmark main_editorial.py streamlit_app.py ui_checks
```

The [runner CLI](benchmark_runner.py) only plans runs. Three repetitions
give 57 planned development calls and 120 planned test calls. Programmatic `run()`
requires an explicitly supplied `ExternalMethodologyService`, authorized
synthetic API request, journal configuration, split, checkpoint path and
positive call limit. The service owns [reservations and settlement](../docs/API_BUDGET_CONTROL.md).
Use one persistent ledger and a private checkpoint directory outside Git.
Open an existing benchmark ledger with `BudgetController.open_existing`.
Follow the [SDK configuration](../docs/OPENAI_PROVIDER.md) and
[recovery procedure](../docs/API_BUDGET_CONTROL.md#benchmark-recovery).
See the [local rehearsal and recovery steps](../docs/SCIENTIFIC_BENCHMARK_RUNBOOK.md).
The runner CLI remains offline. A separate [local batch launcher](operator_run.py)
requires an independently approved plan pin, expected completed count,
explicit batch limit and current owner authorization. Follow the
[local execution procedure](../docs/SCIENTIFIC_BENCHMARK_RUNBOOK.md#approved-local-batch-launcher).

The [M24.1 operator CLI](operator_preview.py) wraps `benchmark_runner.preview()`.
It requires the independently retained manifest digest, ledger UUID and
ledger path digest. Its non-reserving snapshot grants no authority to dispatch.
Follow the [offline operator preview procedure](../docs/SCIENTIFIC_BENCHMARK_RUNBOOK.md#offline-operator-preview)
for the required private inputs, fixed planning profile, report and exit codes.
The lightweight runner commands above still work without a freeze or ledger.

### M20.4 - Approved execution limits

Before requesting authorization, use offline preview(service, ...) with
config, split, checkpoint, repeats, manifest (path), manifest_pin (trusted
SHA-256), total_calls (cumulative for this split) and max_pln (positive
Decimal). Review the returned identity, plan pin, maximum and available
funds. Check `requires_reconciliation` and `budget_ready` separately from
the balance. A null `pending_calls` signals a blocked history check.
The full plan must fit its cost ceiling. Only outstanding calls must fit
the remaining balance. Verify model access, cache prices, provider balance and scientific
approval separately. No preview or digest grants permission to dispatch.

Keep the approved pin independently. Pass it unchanged as approved_pin
to run() with the same arguments, request and a positive per-batch
max_calls. Never regenerate approval automatically on resume. Each start
checks the freeze and exact case bytes. References stay local. The entire
approved allocation must fit max_pln at the configured reservation rate.
Remaining calls must fit the shared ledger. This check does not lock funds
for future calls. Per-call budget controls still apply.

Keep one checkpoint per approved plan with its adjacent .guard file.
A missing or stale companion blocks resumption. Stop and reconcile on
failure. The guard detects accidental single-file rollback, not joint
restoration or deletion of both files. Retain both and the shared ledger.
Older checkpoints remain reviewable but cannot resume under M20.4.

The runner writes v3. Resume requires exact identity agreement, including
split, repetitions, model, prompt and schema versions, journal digest, dataset
digest, provider settings, timeout, budget, prices, persistent ledger ID and path digest. The case
digest covers serialized case data only. It cannot replace the freeze
manifest of exact file bytes, including references. Unresolved attempts
or model drift block automatic continuation. Never clear the checkpoint,
ledger or attempt marker to bypass reconciliation.

Completed records preserve structured responses, execution provenance,
estimated cost and usage. Unknown cache and reasoning counts remain null.
The runner records the original service response. The separate
`ScreeningPipeline` report adjustment for incomplete source coverage
does not run here. Adjudication and scoring apply M09 separately.


### Interrupted runs

Read `run_status` and `stop_reason` before using results. A batch limit
pauses a run. The approved cumulative limit ends it, even for a pilot.
A model change stops the experiment even on the last call. Keep both
original results separate from scoring. A handled failure updates the
guard and stops execution without an automatic retry.

1. Stop other writers. Preserve the checkpoint, guard, lock, attempt
   markers, ledger and independently recorded pins. Never delete or
   regenerate these files to force a retry.
2. If a crash left a stale guard, run
   `python -m scientific_benchmark.adjudication "$HOME/.aes-private/checkpoint.json" --diagnose`.
   This prints unverified counts only. It cannot authorize continuation,
   create review records or score results.
3. Reconcile each reservation against the project billing history. Retain
   the full reservation while billing is uncertain. A confirmed local
   block before dispatch leaves the trial unexecuted. Uncertain dispatch
   requires investigation. Preserve the failure code and the known
   settlement for a rejected response. Never infer a zero charge.
4. Escalate inconsistent snapshots for manual recovery. Resume only from
   a consistent, approved, resumable state after confirming the budget
   and the scope of any remaining authorization.

## Offline adjudication workflow

Offline adjudication accepts checkpoint versions 2 and 3. Both use the same
case, run and response format. Version 3 adds cache pricing and detailed
token counts, which may be null. Early v3 checkpoints may lack explicit
prompt cache options. Review preserves the original checkpoint without
inferring missing usage or converting versions. Version 2 remains read-only
for review and cannot resume under the v3 runner. Never relabel a checkpoint.

For runner checkpoints, adjudication checks provider and budget settings
and compares completed executions with the requested model, prompt, schema,
reasoning effort, output cap, service tier and storage setting. Completed
records must share one resolved model ID. Explicit nulls are allowed when
all IDs are unknown. A missing ID field is invalid. Minimal v2 review inputs
without settings or execution metadata cannot establish model consistency.
These checks do not authenticate checkpoints or reconstruct billing.

Use private files outside the repository. The following commands assume an
existing development checkpoint with three repetitions. They make no API calls.
Use fresh paths for all outputs. For current checkpoints, supply the
separately retained manifest digest `$pin` and approved plan digest
`$approvedPin`. Do not derive approval from the checkpoint.
Run the scoring command only after meeting the [prerequisites for the selected evaluation](#readiness-and-remaining-prerequisites).

```powershell
python -m scientific_benchmark.adjudication "$HOME/.aes-private/checkpoint.json" "$HOME/.aes-private/adjudication.json"
# Review against the excerpt and reference. Save the decisions as reviewed.json.
python -m scientific_benchmark.adjudication "$HOME/.aes-private/checkpoint.json" "$HOME/.aes-private/final.json" --reviewed "$HOME/.aes-private/reviewed.json"
python -m scientific_benchmark.evaluation --split development --repeats 3 --records "$HOME/.aes-private/final.json" --checkpoint "$HOME/.aes-private/checkpoint.json" --approved-pin $approvedPin --manifest "$HOME/.aes-private/dataset-v1.json" --manifest-pin $pin --bootstrap --output "$HOME/.aes-private/report.json"
```

The draft and final records identify the plan, complete checkpoint state
and manifest. Regenerate old drafts before review. Editing these fields,
combining experiments or using a stale draft invalidates the review.
The CLI checks the guard against the exact checkpoint bytes. It verifies
the plan, split, repetitions, freeze and exact reference bytes used for
scoring, and replays the final decisions against the guarded source.
These checks detect mismatches. They cannot authenticate the reviewer
or prevent deliberate rewriting of all files. Programmatic metric
functions and legacy or template scoring remain unverified. Only the
checked CLI path sets `inputs_verified=true`.

The draft preserves findings, planned runs and the original assessment status.
Finalization rejects an edited or missing status. Assign an outcome to each
finding, explicitly assess fabrication, and set adjudicated=true after
review. A known rejection requires `invalid_output` and human confirmation.
Keep known technical results and explicit fabrication judgments even if
the response has no scored findings. An invalid source location counts as
a failed check. Output-filter rejection before that check leaves it null.
Unknown attempts require an explicit `provider_error` or `invalid_output`
decision. Only confirmed nondispatch or an unattempted trial qualifies as
`not_run`, with no technical assessments. Reconcile billing separately. The converter rejects changed findings and incomplete review records
and refuses to overwrite an existing output. It does not authenticate reviewers
or independently validate scientific labels. The evaluator's metrics are not
evidence of scientific performance until actual runs and reference review exist.

### M16 - Offline uncertainty estimates

Use `--bootstrap` for the exploratory report. Omitting it preserves point-only
output. Supply retained references and matching records after M10 exclusions.
The primary metric is `target_detection_end_to_end.recall`. For each split,
draw 10,000 samples of sorted case IDs with replacement (local seed 42),
keeping every repeat together. Each interval uses the linearly interpolated
2.5th and 97.5th percentiles of defined values only. See `bootstrap.intervals`
for bounds and undefined counts per metric. All-undefined bounds are null.
These intervals describe the synthetic case mix and establish no pass threshold.

### M17 - Single-expert class agreement

Only after saving all selected R2 judgments, prepare a private JSON file
outside version control for each split. Transcribe the original unaided
class before discussion from each round. Never substitute the agreed
reference class. Document reconstructed labels, earlier feedback and
uncertain exposure separately. If an initial class cannot be established,
record the gap and resolve it before analysis. Do not silently drop IDs.

Example structure with illustrative labels and dates only:

```json
{
  "split": "development",
  "selected": ["M001"],
  "r1": [{"case_id":"M001","label":"no_issue","date":"2026-12-16","reviewer":"owner","source_version":"v1","criteria_version":"1"}],
  "r2": [{"case_id":"M001","label":"observed_issue","date":"2026-12-23","reviewer":"owner","source_version":"v1","criteria_version":"1"}]
}
```

Preserve the original private R2 Markdown plan separately before review.
Supply it via the required --plan option. Each level-two heading starts
with the case ID (e.g. ## M001). The report records the plan SHA-256.
Use the archived original to check this digest. A changed plan cannot
be detected from a jointly edited plan and input alone.

Copy the full prespecified ID list from the R2 plan into selected. R1 may
include the rest of that split. R2 must match the selection exactly.
Use actual assessment dates and verify seven full days have elapsed
before reassessment. The tool checks calendar dates and declared metadata
only. It cannot verify masking, timestamps or the original source bytes.

```powershell
python -m scientific_benchmark.agreement "$HOME/.aes-private/development-pairs.json" "$HOME/.aes-private/development-agreement.json" --plan "$HOME/.aes-private/AES_R2_development.md"
```

Use a new private output path for each report. Rows represent R1 and
columns R2. Observed agreement is the matching fraction. Expected
agreement is the sum of products of corresponding marginal proportions.
Unweighted Cohen's kappa is (observed - expected) / (1 - expected),
reported as null when expected agreement is one. Interpret descriptively
alongside counts and class imbalance. No pass threshold applies.
Compare evidence, rationale and disposition manually even for matching
classes. Resolve and log discrepancies under protocol section 9 before
freezing. This measures within-reviewer consistency only.

### M18 - Offline dataset integrity (protocol section 11)

Only after R2 and reconciliation, use a clean committed checkout with
final retained cases and matching references. The owner must confirm
the actual review record. The flag is an attestation, not an audit.
Use a fresh version and a new file in an existing protected private
directory outside the checkout. The following is an example for later use.

```powershell
python -m scientific_benchmark.freeze create "$HOME/.aes-private/dataset-v1.json" --version v1 --review-reconciled
```

Record the printed SHA-256 separately in a trusted, access-controlled
version history. Protect the manifest and preserve the original checkout.
The manifest records the local calendar date, HEAD, versions, split IDs,
class counts and raw SHA-256 hashes of both case files, the references,
protocol and evaluator. Even line-ending changes affect verification.

Before each experiment and evaluation, set $pin from the trusted record:

```powershell
python -m scientific_benchmark.freeze verify "$HOME/.aes-private/dataset-v1.json" --sha256 $pin
if ($LASTEXITCODE -ne 0) { throw "Stop and investigate the integrity failure" }
```

Programmatic run() and verified CLI scoring repeat this verification.
Stop on any error, document the investigation and preserve prior versions.
Review and version corrections separately. Link the pin to a separate fixed
experiment record covering model, prompt, schema, generation settings,
repeats, cache and pricing before execution. Dataset integrity alone
does not establish review completion or authorize model calls.

### M19 - Private statistical report

After M18 integrity verification and authorized evaluation, render the
M16 JSON generated with `--bootstrap` for one split at a time:

```powershell
python -m scientific_benchmark.report "$HOME/.aes-private/report.json" "$HOME/.aes-private/report.md"
```

Choose a fresh output outside the checkout. The command summarizes
aggregate metrics offline and refuses to overwrite an existing report.
N/A denotes an undefined estimate or interval. Preserve the source JSON,
manifest pin, experimental configuration and review log separately.
The displayed SHA-256 links the summary to its exact input bytes.
It does not authenticate the input or replace M18 verification.

### CR-03 - Integrity checks

Completed runs require explicit true schema and source location checks.
Rebuild incomplete records from the reviewed checkpoint. Never fill in
missing verification flags by assumption. Report generation reconciles
target metrics with counts. It cannot reproduce bootstrap draws from
aggregates. A percentile interval need not contain the point estimate.

After approved M10 exclusions, update both case lists, matching references
and affected records templates together. Keep the original private review
plan intact. Fixture tests compare retained IDs and planned repeats.
