# API Budget Controller

## Purpose

The budget controller enforces a transactional application-level spending limit.
The [preflight configuration](API_PREFLIGHT_CONFIGURATION.md) records the
reviewed planning assumptions. Deployment configuration supplies the limit and prices.

## Behavior

- Uses SQLite transactions (`BEGIN IMMEDIATE`) to serialize reservations
  across processes sharing the same database.
- Reserves estimated maximum input/output token cost before dispatch.
- Uses decimal arithmetic and configurable USD-per-million-token rates and
  USD/PLN conversion.
- Reconciles reservations against provider-reported input, output,
  cached input and cache-write token usage.
- Prices known cache reads and writes at their configured rates when cache
  pricing is enabled. For remaining input tokens, it uses the highest of the
  standard rate and the rates for cache categories with unknown counts.
  Unknown usage remains null. Both cache prices must be configured
  together. Without them, reported nonzero cache usage cannot be priced.
- Records reasoning tokens without charging them twice.
- Persists dispatch intent before external transfer.
- Permits only one active dispatch per shared ledger.
- Validates financial ledger values before dispatch.
- Rechecks the configured budget limit before dispatch.
- Keeps the full reservation charged when billing is uncertain.
- Rejects new reservations that would exceed the configured budget.
- Does not perform network requests and does not contain API credentials.

## Required integration contract

The caller must:
1. Estimate or conservatively bound input tokens before dispatch.
2. Reserve the configured maximum output tokens.
3. Obtain a reservation before invoking the provider.
4. Persist dispatch intent using begin_dispatch() before network access.
5. Settle known provider-reported usage, including failed responses.
6. Mark the reservation uncertain if request billing cannot be determined.
7. Never release a reservation merely because the client timed out; the server
   may have processed and billed the request.

The controller is wired into ExternalMethodologyService, not the low-level
OpenAIProvider. The external service reserves before dispatch and settles
known usage before scientific output validation. If settlement and
uncertainty recording both fail, the persisted dispatch marker
continues to block subsequent calls, including after restart. The adapter alone is not
a safe entry point.

Only terminal Responses API envelopes supply final token counts. Input and
output counts must be nonnegative integers. If present, `total_tokens` must
be an integer equal to their sum. Cached and cache-write tokens together
cannot exceed input tokens. Reasoning tokens must fit within output tokens
and are never added to the output bill a second time. Missing optional
details stay unknown. Missing required counts, malformed details or
conflicting totals keep the full reservation pending reconciliation.

## Pricing and limits

Do not treat example rates as current OpenAI prices. The application owner must
verify the selected API model's current input/output prices and configure them
explicitly, along with a conservative exchange rate. Recheck prices when the
model or provider pricing changes.

The configured limit is a software-side budget gate, not a billing guarantee.
Provider-side project limits should also be configured. Taxes, currency
conversion fees and pricing dimensions not represented by input/output tokens
must be considered separately.

The reviewed smoke configuration enforces static minimum rates.
The generic controller remains deployment-configurable. The minimum
rates do not independently guarantee current provider pricing.

## Storage

Use a persistent local SQLite database with appropriate filesystem
permissions and backups. All workers that share one project budget must point
to the same database. Do not place the ledger in a temporary directory or
commit it to Git. A lost ledger can invalidate the application's spending
controls.

SQLite migrations are additive, transactional and idempotent.
Reserved and actual token counts are stored separately. Historical
usage details remain NULL rather than being reconstructed. Legacy
pending reservations are conservatively treated as potentially dispatched.

### Benchmark recovery

Use `BudgetController(path, config)` for initial provisioning or the
additive migration of a verified, backed-up legacy ledger. Use
`BudgetController.open_existing(path, config)` for subsequent benchmark
sessions. It requires the initialized database. After initialization,
connections never recreate a missing file. A persistent ledger UUID and
path digest are part of each new plan. Check the original trusted plan
pin before any resumption.

Each benchmark reservation and its unique plan, case and repetition
mapping share one SQLite transaction. Preview and resume compare both
directions of the plan history, including reservation IDs, settled costs
and dispatch markers. A replaced ledger, a partial restore or an
unexpected extra attempt blocks continuation. Reservations retain their
pricing configuration. A change before dispatch blocks the request,
including an offsetting change with the same estimated amount.

Preserve a consistent backup of the ledger, checkpoint, guard and
independently retained pins. A coordinated rollback of all copies or
loss of unrelated project charges cannot be ruled out locally. Confirm
project-wide billing separately. Never start a fresh ledger to recover
from lost state.

### Owner re-enrollment B before the first benchmark attempt

This exception covers loss of the original independent ledger identity
record after migration, before any benchmark attempt. It permits a new
prospective baseline for offline preview. Historical ledger identity
remains unverified. A coordinated replacement of local evidence could pass
these checks. File hashes establish consistency with retained records only.

1. Stop all writers. Preserve the existing ledger, pre-migration backup,
   original smoke receipt and incident evidence outside Git. Stop on any
   sidecar, pending operation, previous plan to resume, checkpoint, guard,
   lock, attempt or indication of rollback. Do not repair or replace files.
2. On read-only copies check SQLite integrity, migration fields, exactly one
   well-formed ledger UUID and zero benchmark attempts. Compare all legacy
   transaction fields against the backup. Require a single settled smoke
   transaction, no pending or uncertain charges, and agreement with the
   original smoke receipt and independently reviewed provider usage and
   billing, allowing for documented conversion and display rounding.
3. Preserve a verified snapshot and an incident report binding the input
   hashes. Record the missing original identity and the limits of the
   evidence. Recheck all inputs against the report before and after the
   owner's explicit local decision. Reject unexplained differences.
4. Only the owner may accept custody and establish a new baseline. Record
   the UUID from the reviewed snapshot and the UTF-8 SHA-256 of the fixed,
   resolved ledger path in a new, exclusive record. Include the UTC decision
   time, evidence references, version 1, decision `OWNER_REENROLLED_B`,
   `original_identity_verified=false`, `prior_plan_resume=false` and
   `api_authorized=false`. Never overwrite or silently regenerate a record.
5. Keep a protected external copy of the record and retain its SHA-256
   independently. Verify the record against that digest before each use.
   Compare both identity fields with the selected ledger and confirm that
   the snapshot and current ledger still match before the first preview.
   Stop on any missing evidence, uncertainty or mismatch.

Follow the [offline preview procedure](SCIENTIFIC_BENCHMARK_RUNBOOK.md#offline-operator-preview).
These checks are manual prerequisites. The CLI cannot establish provenance
or enforce the owner's decision. This exception grants no live execution,
prior-plan resumption, budget reset or change to the normal live controls.

### Prospective use after re-enrollment B

The owner approved this procedure on 2026-12-29. No spending was approved.
Only a new synthetic development plan created after re-enrollment is
eligible for separate batch approval under the
[development gates](SCIENTIFIC_BENCHMARK_RUNBOOK.md#development-gates-after-re-enrollment-b).
Keep the original record and all false flags unchanged. They describe the
recovery decision. Never promote the record itself to an API authorization.

Before the first paid batch, repeat the evidence checks above against
the preserved snapshot, current ledger and independent billing evidence.
Require zero benchmark attempts and no unresolved reservations. Record
owner acceptance of the residual provenance risk and the separate batch
decision outside Git. Stop if evidence is missing or inconsistent.

After dispatch, preserve the original snapshot as historical evidence.
The working ledger is expected to change. Recheck the independent record
digest, UUID and path for every batch. Reconcile all changes against the
same post-enrollment plan, checkpoint, guard, reservations and provider
charges. Never restore the old snapshot to satisfy an equality check.
No earlier allocation may be resumed. Test requires a separate review
after development and is outside this exception.

## Known limitations

- Undispatched reservations may remain charged after an interrupted or denied dispatch. The initial-dispatch procedure below excludes undispatched rows.
- Workers sharing a ledger must use consistent, reviewed budget and pricing configuration.

- The module models standard input, cached input, cache-write and output pricing.
- Tool calls, image/audio tokens and other billing dimensions remain unsupported.
- Ledger validation does not provide cryptographic tamper protection.
- Physical disk failure and power-loss durability have not been independently tested.
- Cache-aware estimates have not been reconciled with a new live API response.
- An actual charge may exceed a reservation if the token estimate or price
  configuration is wrong; the actual amount is recorded and subsequent calls
  are blocked until reconciliation, even below the total limit. Uncertain
  reservations also block subsequent calls; see the limited administrative
  procedure below. Existing in-flight reservations are not cancelled.
- Human review and provider-side billing controls remain necessary; do not assume project alerts
  enforce a hard spending cap.

## Administrative settlement of an initial development incident

Only the owner may settle a single mapped development attempt with a stopped,
guarded checkpoint, dispatch intent, unknown outcome, no usage cost and exactly
one uncertain reservation. This workflow assumes a trusted operator on a
private machine. The CLI cannot authenticate that person or establish that a
billing document is genuine or complete. No automated inference is allowed.

Use independent provider evidence attributable to the specific attempt
(project, time window and available request records). Require a definitive
no-charge finding or a documented amount reconciled against provider billing
and the original pricing and conversion policy. Preserve the evidence and
calculation privately. An empty usage view, rounded totals, local paste test,
elapsed time or status code alone cannot establish zero cost. If the evidence
is insufficient, keep the full reservation blocked and escalate to provider
support. Do not retry, substitute a ledger or start a new allocation.

The [offline procedure](SCIENTIFIC_BENCHMARK_RUNBOOK.md#initial-dispatch-incident)
records the previous status, original reservation, actual cost, UTC time
and evidence, decision and ledger digests in budget_reconciliations in the
same SQLite transaction as settlement. Token details remain unknown.
Overruns still block dispatch. The original checkpoint remains stopped
and unscorable even after a confirmed zero charge. The zero-attempt
re-enrollment gate cannot be reused. Any future experiment requires a
separate recovery review, new clean revision, freeze, plan and approval.

### M27-03 owner exception for the first stopped development attempt

The owner approved a separate internal disposition on 2027-01-01. Only for
this incident, the owner may accept residual billing risk and retain the
entire 0.500280 PLN reservation indefinitely without provider confirmation.
The amount is already included in committed funds. Never count it twice.
The provider cost remains unknown and could exceed the reservation.
Keep the original uncertain row, null actual cost and checkpoint unchanged.
The single budget_retentions row identifies the attempt, amount, UTC time
and digests of the pre-change ledger, owner record and exact decision.
The CLI checks the stopped development artifacts and the owner must verify
the original incident identity privately. No automatic exception applies.
Only the matching dispatch block is lifted. The old plan remains prohibited.
If later billing evidence conflicts, stop and review before any further use.
All other incidents retain the ordinary evidence and escalation requirements.

### M27-03B supplementary decisions

For subsequent stopped synthetic DEV plans the owner may separately
authorize retention of one unresolved final dispatch per plan under the
same 0.500280 PLN conditions. Each decision requires its own verified
archive, exact attempt mapping, review of the remaining exposure and
explicit digest approval. No blanket approval or automatic settlement.
The receipt must cover the failed attempt. All earlier completed runs of
that plan must match settled ledger entries. Other pending charges block
retention. The first subsequent write upgrades the singleton table in the
same transaction and preserves every prior field, assigning repetition 1
to the original entry. Keep the original backup. Never run older clients
against the upgraded ledger. All retained amounts remain committed, all
associated plans stay stopped and provider charges remain unknown.
