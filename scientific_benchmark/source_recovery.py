"""Explicit TEST continuation after one reviewed, paid invalid-source response."""

import json
import re
import subprocess
from dataclasses import dataclass
from decimal import Decimal

from scientific_benchmark import freeze

_ALLOWED = {
    "scientific_benchmark/" + name + ".py"
    for name in (
        "benchmark_runner",
        "operator_preview",
        "operator_run",
        "source_recovery",
    )
} | {"tests/test_source_recovery.py", "docs/TEST_SOURCE_RECOVERY.md"}


@dataclass(frozen=True)
class Recovery:
    revision: str
    stop_pin: str

    def __post_init__(self):
        if not re.fullmatch("[a-f0-9]{40}", self.revision) or not re.fullmatch(
            "[a-f0-9]{64}", self.stop_pin
        ):
            raise ValueError("Both recovery approvals are required")

    def verify_manifest(self, path, pin):
        """Check the original frozen inputs plus a separately pinned maintenance revision."""
        root = freeze.ROOT
        raw = path.read_bytes()
        if freeze.digest(raw) != pin:
            raise ValueError("Manifest SHA-256 mismatch")
        saved = json.loads(raw)
        base = saved["revision"]
        if (
            saved["format"] != 1
            or not re.fullmatch("[a-f0-9]{40}", base)
            or base == self.revision
            or freeze.revision(root) != self.revision
        ):
            raise ValueError("Unapproved recovery revision")
        git = ["git", "-C", str(root)]
        subprocess.run(
            [*git, "merge-base", "--is-ancestor", base, self.revision], check=True
        )
        changed = (
            subprocess.check_output(
                [
                    *git,
                    "diff",
                    "--no-renames",
                    "--name-only",
                    "-z",
                    base,
                    self.revision,
                    "--",
                ]
            )
            .decode()
            .split("\0")
        )
        if not set(filter(None, changed)) <= _ALLOWED:
            raise ValueError("Changes outside recovery scope")
        if any(saved[k] != v for k, v in freeze.snapshot(root).items()):
            raise ValueError("Frozen benchmark mismatch")
        return saved

    def validate(self, state, cases):
        """Bind the entire original stop, including its response evidence and cost."""
        identity = state["identity"]
        records = state["records"]
        if (
            identity["split"] != "test"
            or identity["checkpoint_version"] != 3
            or not identity["experiment_settings"]["budget"]["ledger_id"]
        ):
            raise ValueError("Recovery requires a bound TEST plan")
        order = [
            (c["case_id"], i) for c in cases for i in range(1, identity["repeats"] + 1)
        ]
        if [(r["case_id"], r["run"]) for r in records] != order[: len(records)]:
            raise ValueError("Unexpected TEST order")
        failures = [i for i, r in enumerate(records) if r["status"] != "completed"]
        if len(failures) != 1:
            raise ValueError("Expected exactly one reviewed stop")
        index = failures[0]
        bad = records[index]
        if (
            bad["status"] != "unresolved"
            or bad.get("failure") != "invalid_source"
            or bad.get("phase") != "response_received"
            or bad.get("schema_valid") is not True
            or bad.get("source_locations_valid") is not False
            or not bad.get("reservation_id")
            or "response" in bad
        ):
            raise ValueError("Ineligible source failure")
        cost = Decimal(bad["estimated_cost_pln"])
        if not cost.is_finite() or cost <= 0:
            raise ValueError("Invalid failure cost")
        if index + 1 == len(records) and (
            state["run_status"],
            state["stop_reason"],
        ) != ("stopped", "invalid_source"):
            raise ValueError("Unexpected initial stop")
        original = dict(
            state,
            records=records[: index + 1],
            run_status="stopped",
            stop_reason="invalid_source",
        )
        digest = freeze.digest(
            json.dumps(original, sort_keys=True, allow_nan=False).encode()
        )
        if digest != self.stop_pin:
            raise ValueError("Reviewed stop mismatch")
