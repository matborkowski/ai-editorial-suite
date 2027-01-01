"""Offline stopped development incident. No API, no checkpoint repair or retry."""

import argparse
import getpass
import json
import os
import re
import sqlite3
import sys
import warnings
from contextlib import closing
from pathlib import Path

from scientific_benchmark import benchmark_runner as runner
from scientific_benchmark import freeze
from scientific_benchmark.operator_preview import (
    BUDGET,
    _check_checkpoint,
    _private_path,
)
from src.editorial_pipeline.screening.budget_controller import BudgetController


def require(condition):
    if not condition:
        raise ValueError("Inconsistent incident")


def file(path):
    resolved = _private_path(path)
    require(
        resolved.stat().st_nlink == 1
        and not any(
            p.is_symlink() or getattr(p, "is_junction", lambda: False)()
            for p in (path, *path.parents)
        )
    )
    return resolved


def inspect(args, pin, owner_digest):
    ledger, checkpoint, receipt, owner = map(
        file, (args.ledger, args.checkpoint, args.receipt, args.owner)
    )
    guard = file(_check_checkpoint(checkpoint)[0])
    require(len({ledger, checkpoint, receipt, owner, guard}) == 5)
    for suffix in ("-wal", "-shm", "-journal"):
        require(not os.path.lexists(str(ledger) + suffix))
    raw = {p.name: p.read_bytes() for p in (ledger, checkpoint, guard, receipt, owner)}
    require(len(raw) == 5 and freeze.digest(raw[owner.name]) == owner_digest)
    record = json.loads(raw[owner.name])
    require(
        record["decision"] == "OWNER_REENROLLED_B"
        and record["api_authorized"] is False
        and record["prior_plan_resume"] is False
        and record["original_identity_verified"] is False
    )
    state = json.loads(raw[checkpoint.name])
    runner.verify_guard(checkpoint, raw[checkpoint.name], pin)
    identity = state["identity"]
    envelope = json.loads(raw[receipt.name])
    require(
        runner.plan_pin(identity) == pin == envelope["pin"]
        and envelope["identity"] == identity
        and identity["split"] == "development"
        and identity["checkpoint_sha256"] == freeze.digest(str(checkpoint).encode())
        and type(envelope["approved_start_completed_calls"]) is int
        and type(envelope["approved_batch_max_calls"]) is int
        and envelope["completed_calls"] == envelope["approved_start_completed_calls"]
        and envelope["approved_start_completed_calls"]
        + envelope["approved_batch_max_calls"]
        <= identity["total_calls"]
        and 0
        <= envelope["approved_start_completed_calls"]
        < len(state["records"])
        <= envelope["approved_start_completed_calls"]
        + envelope["approved_batch_max_calls"]
        and envelope["approved_batch_max_calls"] > 0
    )
    budget = identity["experiment_settings"]["budget"]
    require(
        budget["ledger_id"] == record["ledger_id"]
        and budget["ledger_path_sha256"]
        == record["ledger_path_sha256"]
        == freeze.digest(str(ledger).encode())
    )
    *completed, row = state["records"]
    require(
        all(
            v["status"] == "completed" and v["estimated_cost_pln"] is not None
            for v in completed
        )
    )
    require(
        state["run_status"] == "stopped"
        and row["status"] == "unresolved"
        and row["phase"] == "dispatch_unknown"
        and row["failure"] == state["stop_reason"]
        and row["estimated_cost_pln"] is None
        and type(row["run"]) is int
        and 1 <= row["run"] <= identity["repeats"]
    )
    key = (pin, row["case_id"], row["run"], row["reservation_id"])
    with closing(sqlite3.connect(":memory:")) as db:
        db.deserialize(raw[ledger.name])
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("PRAGMA query_only=ON")
        require(
            db.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
            and not db.execute("PRAGMA foreign_key_check").fetchall()
            and db.execute("SELECT id,ledger_id FROM budget_identity").fetchall()
            == [(1, record["ledger_id"])]
        )
        retained = BudgetController.retained_attempts(db)
        require(pin not in retained.values())
        attempts = db.execute(
            """SELECT a.case_id,a.repetition,a.reservation_id,b.status,b.actual_pln,b.dispatch_started
            FROM benchmark_attempts a JOIN budget_entries b USING(reservation_id)
            WHERE a.plan_pin=?""",
            (pin,),
        ).fetchall()
        expected = {
            (
                v["case_id"],
                v["run"],
                v["reservation_id"],
                "settled",
                v["estimated_cost_pln"],
                1,
            )
            for v in completed
        }
        expected.add((key[1], key[2], key[3], "uncertain", None, 1))
        require(len(expected) == len(state["records"]) and set(attempts) == expected)
        (entry,) = [
            v
            for v in db.execute(
                "SELECT reservation_id,status,dispatch_started,actual_pln,reserved_pln FROM budget_entries WHERE status!='settled'"
            )
            if v[0] not in retained
        ]
        require(entry[:4] == (key[3], "uncertain", 1, None))
    return raw, key, entry[4], record["ledger_id"]


def run(args, pin, owner_digest):
    require(re.fullmatch("[0-9a-f]{64}", pin))
    recover = getattr(args, "recover_decision", False)
    retain = getattr(args, "retain_full", False)
    require(not retain or (args.actual_pln is None and args.evidence is None))
    if recover:
        require((args.evidence or retain) and args.approve)
    raw, key, reserved, uid = inspect(args, pin, owner_digest)
    archive = args.archive
    _private_path(archive / "summary.json", optional=True)
    require(
        not archive.is_symlink() and archive.resolve() != args.ledger.parent.resolve()
    )
    hashes = {k: freeze.digest(v) for k, v in raw.items()}
    if not args.evidence and not retain:
        require(not args.actual_pln and not args.approve)
        archive.mkdir(mode=0o700, exist_ok=False)
        for name, value in raw.items():
            with (archive / name).open("xb") as f:
                f.write(value)
        require(inspect(args, pin, owner_digest)[0] == raw)
    for name, value in raw.items():
        require(file(archive / name).read_bytes() == value)
    print("Verified unresolved attempt. Reserved PLN:", reserved)
    if not args.evidence and not retain:
        print("Private backup verified. No settlement. No API calls.")
        return
    if retain:
        require(reserved == "0.500280")
        decision = {
            "before": hashes,
            "owner_record": owner_digest,
            "actual_pln": None,
            "attempt": key,
            "action": "M27-03_retain_full_unknown_cost",
            "retained_pln": reserved,
            "api_authorized": False,
            "resume": False,
        }
    else:
        require(
            args.actual_pln
            and re.fullmatch(r"(?:0|[1-9][0-9]{0,8})[.][0-9]{6}", args.actual_pln)
        )
        evidence = file(args.evidence)
        require(
            evidence
            not in {
                p.resolve()
                for p in (args.owner, args.ledger, args.receipt, args.checkpoint)
            }
            and evidence.parent != archive.resolve()
        )
        proof = evidence.read_bytes()
        require(proof.strip() and proof not in raw.values())
        decision = {
            "before": hashes,
            "provider_evidence": freeze.digest(proof),
            "actual_pln": args.actual_pln,
            "attempt": key,
            "action": "financial_settlement_only",
        }
    blob = json.dumps(decision, sort_keys=True).encode()
    digest = freeze.digest(blob)
    if not args.approve:
        print(
            "Retain full PLN, provider cost unknown:" if retain else "Proposed PLN:",
            reserved if retain else args.actual_pln,
            "Private decision SHA-256:",
            digest,
        )
        return
    require(args.approve == digest and inspect(args, pin, owner_digest)[0] == raw)
    controller = BudgetController.open_existing(args.ledger, BUDGET)
    require(controller.ledger_id == uid)
    decision_path = archive / "owner-decision.json"
    if recover:
        require(file(decision_path).read_bytes() == blob)
    else:
        with decision_path.open("xb") as f:
            f.write(blob)
            f.flush()
            os.fsync(f.fileno())
    controller.reconcile_uncertain(
        plan_pin=key[0],
        case_id=key[1],
        repetition=key[2],
        reservation_id=key[3],
        ledger_sha256=hashes[args.ledger.name],
        evidence_sha256=owner_digest if retain else decision["provider_evidence"],
        retain_full=retain,
        decision_sha256=digest,
        actual_pln=args.actual_pln,
    )
    if retain:
        print(
            "Full reservation retained. Provider cost unknown. Plan stopped. No API calls."
        )
        return
    print("Settlement recorded. Original plan remains stopped. No API calls.")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ("ledger", "checkpoint", "receipt", "owner", "archive", "evidence"):
        parser.add_argument("--" + name, type=Path, required=name != "evidence")
    parser.add_argument(
        "--retain-full",
        action="store_true",
        help="M27-03B reviewed DEV incidents only: keep full reservation, provider cost unknown",
    )
    parser.add_argument("--actual-pln")
    parser.add_argument("--approve")
    parser.add_argument("--recover-decision", action="store_true")
    args = parser.parse_args(argv)
    try:
        require(
            sys.stdin.isatty()
            and not any(
                k in os.environ for k in ("CI", "GITHUB_ACTIONS", "OPENAI_API_KEY")
            )
        )
        with warnings.catch_warnings():
            warnings.simplefilter("error", getpass.GetPassWarning)
            run(
                args,
                getpass.getpass("Independent development plan PIN: ").strip(),
                getpass.getpass("Independent owner record SHA-256: ").strip(),
            )
    except (Exception, KeyboardInterrupt):
        print(
            "STOP. Preserve all files and inspect locally. No API calls.",
            file=sys.stderr,
        )
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
