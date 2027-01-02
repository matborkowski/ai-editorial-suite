# Continuing a reviewed TEST source failure

This optional procedure applies to one paid TEST response with a valid schema
and rejected source locations. Preserve the stopped checkpoint, guard, ledger
backup, incident review, original approvals and receipts outside Git. Verify
billing, owner disposition, CI and the exact recovery diff before continuation.
No retry, new plan, automated approval or ledger repair is authorized.

1. Keep the original plan pin, manifest, paths, limits and settings. Verify the
   guarded backup with read_checkpoint and verify_final against the reviewed
   partial results. Confirm the rejected record is invalid_output with unknown
   fabrication status. Independently retain the backup review's
   provenance.checkpoint_state_sha256 as the stop pin. Never derive approval
   from the mutable working checkpoint during execution.
2. Use a clean, reviewed descendant of the frozen commit. Preserve the full
   approved recovery commit SHA independently. The operator verifies ancestry,
   the restricted Git diff, the original manifest digest and frozen snapshot.
   Record the revision change as a protocol deviation in the final report.
3. Add both --recovery-revision and --reviewed-stop-pin to operator_preview
   and, only after separate authorization, operator_run. Use the same values
   throughout. Verify the original plan pin, budget, attempted_calls,
   completed_calls, reviewed_invalid_calls and pending_calls before each batch.
   Use completed_calls for --expected-completed. For example, 87 valid and
   one rejected consume 88 of 120 attempts, leaving 32. The original rejected
   record remains unresolved in raw history and invalid_output for scoring.
   The summary excludes that reviewed rejection from unresolved_calls.
4. Save each receipt. The original stop is reconstructed from the immutable
   record prefix and rechecked under lock. All attempts must match dispatched,
   settled reservations in both directions. A second failure blocks further
   continuation. Preserve evidence and investigate any discrepancy.
5. For scoring use the original clean frozen revision and original manifest.
   Replay final adjudication on the final guarded checkpoint. Retain the
   rejected record as invalid_output. Report the two execution revisions,
   the incident, missing model metadata for the rejected output and any
   limitations on comparability. Do not silently pool incompatible results.
