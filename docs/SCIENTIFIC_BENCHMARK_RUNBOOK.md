# Scientific benchmark rehearsal and recovery

CR-04.4 covers one authorized synthetic experiment at a time. This procedure
does not authorize an API call. The benchmark CLI only prints a plan.
The historical M001 smoke test has already run. Preserve its files.

## Rehearse locally without credentials

Use an activated MVP environment in the repository root. Start a shell without
provider credentials, debug logging or approval flags. Stop on any nonzero
exit code. Use these commands for offline verification.

```powershell
python -m pytest -q tests/test_openai_sdk_contract.py tests/test_scientific_benchmark_runner.py -k cr44
python -m scientific_benchmark.api_smoke
python -m scientific_benchmark.benchmark_runner --split development --repeats 3
python -m scientific_benchmark.benchmark_runner --split test --repeats 3
```

All three command-line summaries must show `api_calls=0`. The two planned
counts equal three times the respective retained case counts. The tests use
temporary SQLite files and local mocks. They include the real SDK parser,
a simulated HTTP redirect and timeout, an interruption after dispatch,
a stale lock, missing or stale guard and a clean two-batch restart.
These checks do not read a private ledger, check a real account or validate
the scientific performance of the model.

## Before requesting approval

1. Complete R2, reconcile the review log and confirm the retained inputs.
   Use the [protocol](SCIENTIFIC_BENCHMARK_VALIDATION_PROTOCOL.md) and
   the [M18 instructions](../scientific_benchmark/README.md#m18---offline-dataset-integrity-protocol-section-11).
   Record the clean revision, remote CI results, manifest and independently
   retained manifest digest. Do not mix development and test checkpoints.
2. Use a protected local directory outside Git with one shared ledger.
   Before first use of the new schema, verify and back up the original
   ledger and reconcile prior spending, including M001. Provision or migrate
   deliberately using the [ledger procedure](API_BUDGET_CONTROL.md#benchmark-recovery).
   Open it with `BudgetController.open_existing` for subsequent sessions.
   Stop on a missing file, unexpected ID, stale lock or unexplained charge.
3. Review the [configuration](API_PREFLIGHT_CONFIGURATION.md) afresh.
   Verify the exact account, project, model access, tier, cache rates, FX
   allowance, bounds, remaining provider funds and software budget. Never
   treat the historical rates as a current quotation.
4. Review the trusted local caller. Use the exact registry pair, an authorized
   synthetic API request and an enabled journal policy. Route only through
   `ExternalMethodologyService`. Use the [client controls](OPENAI_PROVIDER.md).
   Disable automatic retries, redirects, environment proxies and debug logging.
   Reject CI and unreviewed proxy mounts. Review the local batch launcher below.
5. Call `preview` offline using the reviewed service, journal configuration,
   split, repetitions, private checkpoint path, manifest and its trusted
   digest, cumulative call cap and Decimal cost ceiling. Save the identity,
   plan pin, maximum cost, balance and pending count outside Git. A positive
   balance alone is insufficient. Require `budget_ready=true`, no
   reconciliation flag and a positive expected pending count. Check locks
   separately. Preview grants no authority and reserves no money.
6. Obtain explicit owner approval for the plan, maximum calls, cost and
   batch scope, including the expected completed count. Retain the approved plan pin independently. Stop on any
   discrepancy. A trusted caller may then pass the same plan, original
   approved pin, authorized request and explicit batch limit to `run`.
   No unattended loop or automatic retry is authorized.

## Offline operator preview

Use this command for step 5 after completing steps 1–4. Run from the
clean checkout recorded in the frozen manifest. Read `$pin` from the
independently retained SHA-256 record (64 lowercase hex characters).
Never calculate a replacement pin from the file being checked. Stop other
writers and use an existing protected local directory outside Git for all
paths. Manifest and ledger must be existing regular files. Checkpoint and
guard must be regular files if present. Avoid symlinks, Windows device
names, UNC paths and alternate data streams. Use a distinct checkpoint for
each plan and a new output name for every preview.

For offline preview, an owner who has completed every step of
[re-enrollment B](API_BUDGET_CONTROL.md#owner-re-enrollment-b-before-the-first-benchmark-attempt)
may use the separately retained new owner record in place of the missing
original provisioning record. Verify its independently retained digest,
decision and restrictions first. Use its recorded values as the expected
inputs below. Stop if either comparison fails. Do not use a preview based
on this exception as authority to launch or resume a paid batch.
For separate prospective approval see the [development gates](#development-gates-after-re-enrollment-b).

Supply `$ledgerId` and `$ledgerPathSha256` from the independent trusted
record made when the shared ledger was provisioned or verified. Enter the
ledger UUID exactly as recorded, in lowercase with hyphens.
The second value is the lowercase SHA-256 of the
UTF-8 bytes of the resolved absolute path string, exactly as recorded by
the service, including case and separators. It does not hash SQLite file
contents. Never derive either expected value from the selected database,
the command's path argument or a new preview. Stop if the trusted record
is missing or either value differs. The example illustrates a development
pilot only.

```powershell
python -m scientific_benchmark.operator_preview `
  --manifest "$HOME/.aes-private/dataset-v1.json" --manifest-pin $pin `
  --ledger "$HOME/.aes-private/budget.sqlite3" `
  --expected-ledger-id $ledgerId --expected-ledger-path-sha256 $ledgerPathSha256 `
  --checkpoint "$HOME/.aes-private/development-pilot.json" `
  --split development --repeats 3 --total-calls 2 --max-pln 1.01 `
  --output "$HOME/.aes-private/development-preview-01.json"
```

The operator uses the [reviewed planning assumptions](API_PREFLIGHT_CONFIGURATION.md)
including cache pricing, conversion, token bounds and the software budget.
It explicitly requests medium reasoning effort and a 120-second timeout
in the experiment identity.
The plan binds the synthetic journal configuration
`JournalConfig(journal_name="Synthetic benchmark", external_ai_allowed=True)`
for identity compatibility. The service has an empty approval registry and
an inert client. The CLI has no execution mode, credential input or network
preflight. It opens the ledger with `BudgetController.open_existing` without
provisioning, migration, reservation or settlement. SQLite still requires
normal locking access. The CLI checks the path before opening the ledger
and checks its UUID before preview. It also checks both values in the plan.

Preview is a non-reserving snapshot. The CLI checks for checkpoint
`.lock`, `.tmp` and `.guard.tmp` files before preview and again immediately
before exclusive report creation. Either check stops on a detected writer
or leftover file. These checks do not lock the checkpoint or prevent a
writer from completing between checks or starting after the last check.
Keep writers stopped and recheck the budget before any authorized work.

Use `development` or `test`, positive integer repeats and a positive
cumulative cap no greater than the full split plan. The CLI bounds the
full plan at 100,000 case/repetition pairs to limit runner memory.
Enter a positive PLN ceiling in plain decimal notation with up to 28
digits on each side of the decimal point. Retain the same precision on
resume because the serialized ceiling is part of the plan identity.

The private JSON includes the runner's `identity` and `pin`. Standard
output omits the identity. Both report `api_calls=0`, full split size
including repetitions (`planned_calls`), cumulative cap (`total_calls`),
and verified `completed_calls` and `pending_calls` within that cap.
Both progress counts are null when history cannot be verified.
`maximum_pln` covers the entire cap. Only outstanding calls must fit
`remaining_pln`. Check `requires_reconciliation` independently of balance.

- Exit 0 means the saved preview has `budget_ready=true`. No funds are
  reserved and no scientific or financial approval is granted.
- Exit 3 means the report was saved with `budget_ready=false`. Stop and
  inspect history, funds, ceiling and reconciliation. Zero pending calls
  means the allocation is complete.
- Exit 2 indicates invalid CLI arguments. Exit 1 indicates a failed check
  or file operation. Check the freeze, limits, ledger, checkpoint companions
  and destination. Treat any interrupted output as incomplete. Never
  overwrite it or clear locks or temporary files to bypass a failure.

Malformed checkpoints always require investigation. Invalid JSON raises a
value error handled by the runner as unverified history (exit 3 with both
progress counts null). A structurally invalid object such as `{}` lacks the
required identity and raises a key error outside that handler (exit 1,
sanitized diagnostic and no report). Neither outcome establishes zero
completed calls. Preserve the checkpoint and follow the incident procedure.

## Development gates after re-enrollment B

These manual gates supplement steps 1–6. The CLI checks plan consistency
but cannot authenticate the owner, verify an audit or approve spending.
Record decisions privately. Stop on any unmet gate.

1. Use the dedicated benchmark interpreter in `.aes-benchmark-venv` for
   tests, freeze, preview and execution. Install MVP dependencies only.
   Verify interpreter and package versions, run `pip check` and confirm
   Pillow and Streamlit are absent. Run the SDK contract, operator preview
   and benchmark runner tests offline. Require passing applicable tests
   and explain platform skips. Use a separate audit environment to run
   `pip-audit --strict --path` against the benchmark site-packages.
   Compare the full package/version inventory with the audited set.
   Require success, no skipped packages and no known vulnerabilities.
   Retain dated results. Repeat after any environment change.
2. Review CI on the exact clean revision. Only a documented failure
   confined to the optional UI dependency audit for Pillow may be
   isolated for this CLI experiment. Require all other jobs to pass.
   Keep the UI audit enabled and report its failure. Block merge and
   release until the full required CI suite passes.
3. Apply the [ledger checks](API_BUDGET_CONTROL.md#prospective-use-after-re-enrollment-b).
   Freeze the current revision and retain its independent manifest digest.
   Archive the unused two-call preview and its pin. Never extend that
   allocation or reuse its checkpoint. The two-call examples elsewhere
   in this runbook are historical illustrations and must not be used
   for this plan.
4. Create a fresh offline preview with a distinct private checkpoint and
   output, 19 retained synthetic development cases, three repeats, `--total-calls 57`
   and `--max-pln 28.515960`. Preserve the exact decimal string. Verify
   the reviewed model, settings, account access, pricing, available funds,
   shared ledger, plan identity and independently retained plan pin.
   Initially require 57 planned and pending, zero completed, budget ready,
   no reconciliation and zero API calls. Stop and reassess on price drift.
5. Obtain fresh explicit owner approval for the specific plan pin, model,
   split, cumulative ceiling, starting count and batch exposure. The first
   approval covers only `--expected-completed 0 --max-calls 2`. At the
   reviewed rates this reserves up to PLN 1.000560 across two calls.
   The plan ceiling is checked against estimates. It is not a provider
   billing cap. The launcher accepts other batch sizes, so manually verify
   the arguments before dispatch. Never start a loop or retry automatically.
6. Stop after at most two attempts. Case-major ordering means repetitions
   one and two of the first case, not two independent cases. Expect
   `paused / batch_limit`, two completed and zero unresolved. On any
   discrepancy follow the [incident procedure](#incident-procedure).
   Review both outputs, source references, usage, cache accounting,
   actual charges, checkpoint guard and ledger before continuing.
   Keep the same pin and checkpoint. The remaining 55 calls need new
   explicit batch approval and verified progress. Never replay the pilot.
7. Keep test locked until development is complete and reviewed. Freeze
   final settings and scoring rules, then require a separate test plan,
   checkpoint, eligibility review and explicit cost approval.

## Approved local batch launcher

`scientific_benchmark.operator_run` is a separate, local-only execution
entry point. It makes no calls without the explicit `--execute` flag and
all required approval arguments. Complete steps 1–6 above before invoking
it. The example is illustrative, not an authorization. Use the same
trusted pins, split, repetitions, cumulative cap, cost ceiling and
checkpoint as the reviewed offline preview. Choose a new receipt path
outside Git. Use a protected local environment with the dedicated project
credential already configured; never put the key on the command line.
Confirm the current project, rates and available funding separately.

```powershell
python -m scientific_benchmark.operator_run --execute `
  --manifest "$HOME/.aes-private/dataset-v1.json" --manifest-pin $pin `
  --ledger "$HOME/.aes-private/budget.sqlite3" `
  --expected-ledger-id $ledgerId --expected-ledger-path-sha256 $ledgerPathSha256 `
  --checkpoint "$HOME/.aes-private/development-pilot.json" `
  --split development --repeats 3 --total-calls 2 --max-pln 1.01 `
  --approved-pin $approvedPlanPin --expected-completed 0 --max-calls 2 `
  --output "$HOME/.aes-private/development-batch-preflight-01.json"
```

The independently retained `$approvedPlanPin` is the plan pin from the
reviewed preview, not its manifest pin. Never derive a replacement from the
launcher or a changed plan. `--expected-completed` and `--max-calls` are
explicitly approved batch limits. The launcher rejects CI/SDK logging,
rechecks the original plan, verified progress and budget using the inert
preview, then checks the model list once on the same isolated client
(no retries, redirects or environment proxies). Require List models Read
and Responses Write. The metadata GET checks visibility only. Exit 2 on
a failed check leaves no new receipt, generation or reservation. Never
automatically retry. A successful check precedes exclusive receipt creation.
The receipt records model_list_verified, starting count and batch limit.
Its api_calls=0 refers to the offline snapshot, excluding the metadata GET.
It is not proof of dispatch or billing. The exact registry pair authorizes
synthetic input only. The runner rechecks the approved plan and starting
progress under the checkpoint lock, and the service reserves and settles
costs in the shared ledger. There is no unattended batch loop or retry.

Exit 0 reports a paused or completed allocation with aggregate counts.
Exit 3 reports a stopped run; exit 1 indicates an exception and can occur
before or after dispatch. Exit 2 indicates invalid arguments. On failure or
interruption inspect the original checkpoint, receipt, guard and ledger;
no exit code establishes zero cost. Preserve all files. Resume only after
verified, reconciled history, a fresh offline preview, unchanged plan pin,
current owner approval of the remaining batch, and a new receipt name.
A stale approved starting count is rejected even if the plan pin is valid.
Do not extend a pilot's cumulative cap. Review the complete allocation
before any new experiment. This launcher is a trusted local operator tool,
not authentication of the operator or proof of account billing or of
review completion. No manuscript uploads or real manuscript dispatch are
permitted.

## Stop, reconcile or continue

| Evidence | Operator action |
|---|---|
| `paused / batch_limit` | Check scope, same pin, guard, ledger, model and remaining funds before another approved batch. |
| `completed / approved_limit` | End this allocation. A limited pilot can leave unexecuted rows. Do not extend its cap. |
| `stopped / model_changed` | Keep both outputs. Do not combine them for scoring. Review comparability. |
| `not_sent` | Leave the trial unexecuted. Check for an outstanding reservation. Do not automatically replay. |
| `in_flight`, `dispatch_unknown`, unknown usage or overrun | Stop. Preserve all reservations and reconcile project charges. Never infer zero cost from missing data. |
| Confirmed rejection after receipt | Preserve known cost and technical flags. Require human disposition. Do not retry. |
| Missing or stale guard, surviving lock or interrupted file replacement | Stop even if all checkpoint rows say completed. Follow the incident procedure below. |

### Incident procedure

1. Stop other writers. Check that the original process is no longer active.
   Record the UTC time, revision, approved pin, split and last known batch.
   Preserve the original checkpoint, `.guard`, `.lock`, temporary files,
   attempt markers and a consistent SQLite backup including relevant journal
   state. Do not edit the database or promote a temporary file.
2. For a parseable checkpoint, the following read-only command returns
   unverified aggregate counts. It cannot grant permission to continue.

   ```powershell
   python -m scientific_benchmark.adjudication "$HOME/.aes-private/checkpoint.json" --diagnose
   ```

   A guard replacement can fail **after** the response and charge were
   recorded. Even `unresolved=0` does not verify the guard or the ledger.
3. On a private read-only copy, match `benchmark_attempts` by approved
   plan pin, case ID and repetition. Join `budget_entries` on
   `reservation_id`. Compare dispatch intent, status, reserved and actual
   amounts against the checkpoint and provider billing evidence. Intent
   alone does not establish receipt. If no reservation ID reached the
   checkpoint, use the plan, case and repetition mapping.
4. Record discrepancies, known and uncertain amounts, evidence and owner
   disposition. Keep all private data outside Git. No automated repair or
   release is provided. Never delete a lock, regenerate a guard, replace
   the ledger or create a new plan to get past a failed check.
5. An unresolved or inconsistent run stays stopped. Escalate recovery to
   the owner. If trustworthy state cannot be established, retain the
   incident as unscorable and stop. A continuation requires a consistent,
   resumable state and current approval.

After an interpretable run, follow the
[offline adjudication workflow](../scientific_benchmark/README.md#offline-adjudication-workflow).
Keep decisions tied to the same guarded checkpoint. Check the original
plan and manifest digests, exact references and `inputs_verified=true`
before using the report. Record single-expert exploratory results separately
from independent validation.

## Initial dispatch incident

The live launcher rejects missing or implausible local keys (fewer than
20 printable ASCII characters or any whitespace) before opening the client
or reserving funds. This heuristic does not verify access. Provider failures
are classified using a fixed allowlist for authentication, permissions, rate
or quota limits, connection errors, timeouts and selected HTTP categories.
No message body or key is logged. Earlier generic errors stay generic.

Stop all writers. Use the audited interpreter in an interactive terminal
without API credentials. Keep all files outside Git. Run
`python -m scientific_benchmark.reconcile` with the following options:

- `--ledger`, `--checkpoint`, `--receipt` and `--owner`: original private
  SQLite file, stopped checkpoint, pre-dispatch receipt and owner record.
- `--archive`: a new private directory beside these files for the first
  invocation. Supply the original plan PIN and owner record digest from
  independent storage at the hidden prompts. Preserve the resulting backup.
  This phase copies the five artifacts including the guard and never settles.
- Only after the [billing review](API_BUDGET_CONTROL.md#administrative-settlement-of-an-initial-development-incident),
  repeat with the same archive and add `--evidence` (separate private evidence
  file) and `--actual-pln` (exact nonnegative value with six decimal places).
  Review and independently retain the proposed decision digest. No change
  to the ledger occurs at this stage.
- Only with explicit owner approval of that exact disposition, repeat the
  proposal with `--approve` and its retained decision digest. Keep the
  exclusive decision file. If interrupted, inspect the ledger journal and
  decision before any action. A decision file alone does not prove a commit.

If the decision was written but settlement failed, stop all writers and
verify the ledger against the original backup and inspect the journal.
Only after confirming no commit and renewing owner approval, repeat the
same approved command with `--recover-decision`. This requires the original
decision bytes and all normal checks. A missing, partial or different
decision, changed ledger or uncertain commit requires manual review.
Never delete or replace the decision. Recovery makes no provider request.

Never modify or resume the original checkpoint. Any missing guard, mismatched
reservation, pending writer or unexplained state stops this workflow.

### M27-03 full retention instead of a provider settlement

Use the initial dispatch incident backup procedure above with the original
plan PIN and owner digest. Confirm the attempt and amount privately.
Use the same five path arguments and verified archive for both steps below.
Keep all credentials out of the process. Do not supply --actual-pln or
--evidence. The absence of billing data does not establish zero cost.

1. Add `--retain-full` for the offline proposal. Verify the amount, preserve
   the private decision digest independently and check the owner decision.
2. After owner review, repeat with `--retain-full --approve DIGEST`.
   Confirm the committed retention row matches the archived decision,
   the balance is unchanged and actual cost remains null. On interruption
   follow the original decision recovery rules. Never retry a dispatch.

The original plan stays stopped. Before any new execution, repeat the
recovery review and freeze on the final revision with separate authorization.

### Subsequent development incidents (M27-03B)

Follow the three offline steps above for each new incident. Use the same
shared ledger, original owner record and the affected plan's own PIN,
checkpoint and last batch receipt. Choose a new private archive per
incident. Never overwrite a previous backup. Inspect the proposal before
approving its digest. Verify all earlier decisions and the new entry by
reservation ID, plan, case and repetition. Keep the original data and
compare committed totals before and after. No TEST or retry is authorized.
