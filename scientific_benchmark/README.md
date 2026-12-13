# AES scientific methodology benchmark — draft v0.6 (synthetic smoke completed)

60 original synthetic English-language excerpts, not real manuscripts.

- development_cases.json: 20 cases (10 observed issues, 5 missing-information cases, 5 no-issue controls).
- test_cases.json: 40 cases (20 observed issues, 10 missing-information cases, 10 no-issue controls).
- ground_truth.json: separate draft reference labels and rationales. Never include these in provider requests.

Each case contains one local source block. IDs are local to a case. Input fields are a benchmark fixture format, not a confirmed AES request schema. No-issue is a benchmark label, not a provider finding type. The reference label concerns the target methodological issue, not completeness of an entire manuscript. Source-block IDs for missing information designate the relevant assessed area, not evidence that an unreported procedure was omitted.

Before scoring: independently review all reference labels, adjudicate ambiguous cases and additional valid findings, verify the adapted fixtures and freeze/version the holdout. Do not tune prompts on the holdout. Single-block excerpts do not test long-document coverage, cross-block references, or full manuscript assessment. All human_verified flags are false. One authorized M001 smoke call has been completed; the full benchmark has not been executed.

AI-assisted scientific review: all 60 excerpts inspected; nine flagged and revised (M007, M012, M028, M031, M037, M038, M039, M040, M057). No labels or splits changed. Independent human review remains pending. Score target-issue detection separately from classification and additional valid findings; missing-information claims apply only to supplied material. Invalid provider outputs must be counted separately and not silently excluded. No API calls were used for this fixture-review stage. Do not treat the current holdout as independently blinded to its designers.

## Offline evaluator — v0.4

`evaluation.py` consumes a human-adjudicated record for every planned case/run. It does not call an API or compare free-text findings automatically. Start with the records template for the selected split. `not_run` is an explicit placeholder, not a negative result. Do not mix development and test runs. A completed record has this shape (illustrative only):

```json
{"case_id":"demo","run":1,"status":"completed","assessment_status":"issues_detected","schema_valid":true,"source_locations_valid":true,"fabricated_data":false,"adjudicated":true,"findings":[{"kind":"observed_issue","outcome":"correct_detection"}]}
```

Each finding must be adjudicated against the reference and the excerpt. Use `correct_detection` for a semantic match and correct class, `incorrect_classification` for a match with wrong class, `false_positive` for an unsupported or redundant finding (document duplication in reviewer notes), or `additional_valid_issue` for a distinct justified finding outside the reference target. Preserve every original finding in adjudication; assign at most one target match per run and classify redundant findings consistently with reviewer notes. No exact string matching. Maintain separate reviewer notes and raw response IDs; never provide the reference to the evaluated model. A missed target is calculated, not entered as a finding. Technical flags should be recorded from raw responses before output rejection when assessable; null/absent means unknown, not pass. `invalid_output` and `provider_error` cannot carry scored findings. Technical fabrication flag requires human assessment; its rate measures fabrication, not success. Source range validity is not semantic evidence validity.

### Assessment status and historical records

`status` describes execution and review. `assessment_status` preserves the
original response status. The adjudicator must keep this field unchanged,
including null when no response exists. A response rejected as `invalid_output`
retains its original status if available but contributes no scored findings.

Evaluator v0.4 rejects completed records with missing, null or unknown
`assessment_status`. Regenerate the draft from the original v2 or v3
checkpoint, verify the decisions against the original findings and finalize
again. Without the original status, leave the result unscored. Never infer
it from an empty finding list. Older noncompleted records and unexecuted
templates can omit the field. Keep v0.3 reports separate from v0.4 results.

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
  `negative_false_alarm_runs` once. Otherwise an inconclusive assessment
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

```powershell
python -m pytest -q tests/test_scientific_evaluation.py
python -m scientific_benchmark.evaluation --split development --records scientific_benchmark/development_records_template.json --repeats 3
```

The template produces an unexecuted-run report, not a scientific result. Metrics with zero denominators are null. Target metrics exclude valid additional findings; strict target metrics penalize wrong classes as FP and FN. End-to-end recall treats unusable positive runs as missed; clean-negative rate counts unusable negative runs as not successful. Conditional metrics are reported separately. Repeat agreement measures target outcome agreement on fully completed cases, not textual agreement or correctness. Repetitions are correlated observations, not independent samples. No confidence intervals, automatic pass/fail decision, semantic source validation or independently validated model performance. Cache-aware cost tracking and the structured checkpoint adapter are implemented and locally tested. Reference labels remain unverified. Keep the benchmark outside production prompts. The standalone M001 smoke incurred an original estimated cost of PLN 0.047751. Detailed historical cache usage is unavailable.

## AES integration draft v0.6

The benchmark and tests are included in the repository. Case and reference JSON files are unchanged from v0.3. Evaluator v0.4 changes inconclusive assessment handling without changing the reference classes or checkpoint format.

From the repository root:

```powershell
python -m scientific_benchmark.benchmark_runner --split development
python -m scientific_benchmark.benchmark_runner --split test
python -m pytest -q tests/test_scientific_evaluation.py tests/test_scientific_benchmark_runner.py
python -m ruff check .
```

The CLI is dry-run only. The Python `run()` function requires an explicitly supplied ExternalMethodologyService, authorized synthetic API request, journal configuration, split, checkpoint path and positive call limit. The service alone owns reservations and billing. Use one persistent ledger and a private checkpoint directory outside the repository. Checkpoints include structured responses for human adjudication, not raw SDK responses. Unknown or unsuccessful runs stop execution and prevent automatic resumption; do not delete the checkpoint or ledger to bypass reconciliation. Checkpoint v3 fingerprints requested generation settings, cache policy, cache pricing, budget parameters and ledger path; incompatible checkpoints cannot resume. Provider-reported model changes stop execution after detection. Reported model IDs are not independently verified snapshots. The separate one-shot smoke entry point is limited to M001 and defaults to dry-run. No full benchmark live CLI is supplied. Completed records include input, output, cached input, cache-write and reasoning token counts, with unavailable details recorded as null. Costs are local estimates rather than provider invoice amounts. Successful records require human adjudication. Independent validation and preflight safety review remain mandatory.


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
existing development checkpoint with three repetitions; they make no API calls.

```powershell
python -m scientific_benchmark.adjudication "$HOME/.aes-private/checkpoint.json" "$HOME/.aes-private/adjudication.json"
# Review the draft against the excerpt and reference; save as reviewed.json.
python -m scientific_benchmark.adjudication "$HOME/.aes-private/checkpoint.json" "$HOME/.aes-private/final.json" --reviewed "$HOME/.aes-private/reviewed.json"
python -m scientific_benchmark.evaluation --split development --repeats 3 --records "$HOME/.aes-private/final.json" --output "$HOME/.aes-private/report.json"
```

The draft preserves findings and planned runs. Assign an outcome to each
finding, explicitly assess fabrication, and set adjudicated=true after
review. Unresolved attempts require explicit provider_error or invalid_output
disposition; reconcile billing separately. Never silently treat them as
not_run. The converter rejects changed findings and incomplete review records
and refuses to overwrite an existing output. It does not authenticate reviewers
or independently validate scientific labels. The evaluator's metrics are not
evidence of scientific performance until actual runs and reference review exist.
