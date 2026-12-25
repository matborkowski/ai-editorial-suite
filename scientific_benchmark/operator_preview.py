"""Offline scientific benchmark preflight. No dispatch or approval mechanism."""

import argparse
import json
import os
import re
import stat
import sys
from decimal import Decimal
from pathlib import Path, PureWindowsPath

from scientific_benchmark import benchmark_runner, freeze
from src.editorial_pipeline.screening.budget_controller import (
    BudgetConfig,
    BudgetController,
    TokenPrice,
)
from src.editorial_pipeline.screening.external_methodology import (
    ExternalMethodologyService,
)
from src.editorial_pipeline.screening.llm_provider_openai import OpenAIProvider
from src.editorial_pipeline.screening.provider_registry import ProviderRegistry
from src.editorial_pipeline.screening_models import JournalConfig

# Fixed planning profile from docs/API_PREFLIGHT_CONFIGURATION.md.
BUDGET = BudgetConfig(
    limit_pln=Decimal("100"),
    usd_to_pln=Decimal("5.50"),
    price=TokenPrice(
        input_usd_per_million=Decimal("2"),
        output_usd_per_million=Decimal("10"),
        cached_input_usd_per_million=Decimal("0.10"),
        cache_write_usd_per_million=Decimal("2.50"),
    ),
    reserve_output_tokens=4096,
)
# The runner materializes every case/repetition pair, even for a small pilot.
MAX_PLAN_SIZE = 100_000
INPUT_TOKEN_BOUND = 20000


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        # argparse normally echoes arbitrary argument values to stderr.
        super().error("Invalid preview arguments. See --help.")


def _arguments(argv: list[str] | None, *, live: bool = False) -> argparse.Namespace:
    parser = _Parser(
        description="Approved synthetic benchmark batch" if live else __doc__,
        allow_abbrev=False,
    )
    for name in ("manifest", "ledger", "checkpoint", "output"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    parser.add_argument("--manifest-pin", required=True, help="Independent SHA-256")
    parser.add_argument(
        "--expected-ledger-id", required=True, help="Trusted lowercase ledger UUID"
    )
    parser.add_argument(
        "--expected-ledger-path-sha256",
        required=True,
        help="Trusted resolved path digest",
    )
    parser.add_argument("--split", choices=freeze.SPLITS, required=True)
    parser.add_argument("--repeats", type=int, required=True)
    parser.add_argument("--total-calls", type=int, required=True, help="Cumulative cap")
    parser.add_argument("--max-pln", required=True, help="Positive decimal ceiling")
    if live:
        parser.add_argument("--execute", action="store_true", required=True)
        parser.add_argument("--approved-pin", required=True)
        parser.add_argument("--expected-completed", type=int, required=True)
        parser.add_argument("--max-calls", type=int, required=True)
    args = parser.parse_args(argv)
    if live and (
        not re.fullmatch(r"[0-9a-f]{64}", args.approved_pin)
        or args.expected_completed < 0
        or args.max_calls < 1
    ):
        parser.error("Invalid batch approval")
    if not re.fullmatch(
        r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", args.expected_ledger_id
    ):
        parser.error("Invalid ledger UUID")
    if not all(
        re.fullmatch(r"[0-9a-f]{64}", pin)
        for pin in (args.manifest_pin, args.expected_ledger_path_sha256)
    ):
        parser.error("Invalid pin")
    if not re.fullmatch(r"[0-9]{1,28}(?:\.[0-9]{1,28})?", args.max_pln):
        parser.error("Invalid ceiling")
    args.max_pln = Decimal(args.max_pln)
    if args.max_pln <= 0 or args.repeats < 1 or args.total_calls < 1:
        parser.error("Positive values required")
    return args


def _check_regular(path: Path, *, optional: bool) -> None:
    try:
        mode = path.lstat().st_mode
    except FileNotFoundError:
        if optional:
            return
        raise
    if not stat.S_ISREG(mode):
        raise ValueError("Expected a regular file")


def _private_path(path: Path, *, optional: bool = False) -> Path:
    # Reject device namespaces and DOS aliases before any filesystem access.
    windows = PureWindowsPath(path)
    if windows.drive.startswith("\\\\") or any(
        ":" in part
        or "?" in part
        or part.endswith((" ", "."))
        or re.fullmatch(
            r"CON|PRN|AUX|NUL|CONIN\$|CONOUT\$|CLOCK\$|(?:COM|LPT)[1-9¹²³]",
            part.partition(".")[0].rstrip().upper(),
        )
        for part in windows.parts
        if part not in (windows.anchor, "..")
    ):
        raise ValueError("Invalid private file")
    _check_regular(path, optional=optional)
    path = path.resolve()
    if path.is_relative_to(freeze.ROOT) or any(
        (parent / ".git").exists() for parent in path.parents
    ):
        raise ValueError("Private files must be outside Git")
    return path


def _check_checkpoint(checkpoint: Path) -> tuple[Path, ...]:
    guard = checkpoint.with_name(checkpoint.name + ".guard")
    lock = checkpoint.with_name(checkpoint.name + ".lock")
    temporary = [p.with_name(p.name + ".tmp") for p in (checkpoint, guard)]
    _check_regular(checkpoint, optional=True)
    _check_regular(guard, optional=True)
    for path in (lock, *temporary):
        try:
            path.lstat()
        except FileNotFoundError:
            continue
        raise ValueError("Check checkpoint companions")
    return guard, lock, *temporary


def _provider(client=None) -> OpenAIProvider:
    return OpenAIProvider(
        model_id="gpt-6.2-sol",
        client=client,
        max_output_tokens=BUDGET.reserve_output_tokens,
        reasoning_effort="medium",
        timeout_seconds=120.0,
    )


def _prepare(args: argparse.Namespace) -> tuple[dict, BudgetController, dict]:
    manifest = _private_path(args.manifest)
    ledger = _private_path(args.ledger)
    checkpoint = args.checkpoint
    companions = _check_checkpoint(checkpoint)
    sidecars = [ledger.with_name(ledger.name + s) for s in ("-wal", "-shm", "-journal")]
    paths = (
        manifest,
        ledger,
        checkpoint,
        *companions,
        *sidecars,
        args.output,
    )
    if len(set(paths)) != len(paths) or args.output.exists():
        raise ValueError("Report requires a separate new file")

    frozen = freeze.verify(freeze.ROOT, manifest, args.manifest_pin)
    planned = frozen["splits"][args.split]["count"] * args.repeats
    if type(planned) is not int or not args.total_calls <= planned <= MAX_PLAN_SIZE:
        raise ValueError("Invalid plan size")

    if freeze.digest(str(ledger).encode("utf-8")) != args.expected_ledger_path_sha256:
        raise ValueError("Unexpected ledger path")
    budget = BudgetController.open_existing(ledger, BUDGET)
    if budget.ledger_id != args.expected_ledger_id:
        raise ValueError("Unexpected ledger identity")
    service = ExternalMethodologyService(
        provider=_provider(client=object()),
        registry=ProviderRegistry(),
        budget=budget,
        input_token_bound=INPUT_TOKEN_BOUND,
    )
    plan_options = dict(
        # Bind the intended journal policy to the pin. The registry denies all calls.
        config=JournalConfig(
            journal_name="Synthetic benchmark", external_ai_allowed=True
        ),
        split=args.split,
        checkpoint=checkpoint,
        repeats=args.repeats,
        manifest=manifest,
        manifest_pin=args.manifest_pin,
        total_calls=args.total_calls,
        max_pln=args.max_pln,
    )
    plan = benchmark_runner.preview(service, **plan_options)
    budget_identity = plan["identity"]["experiment_settings"]["budget"]
    if (
        budget_identity["ledger_id"] != args.expected_ledger_id
        or budget_identity["ledger_path_sha256"] != args.expected_ledger_path_sha256
    ):
        raise ValueError("Preview ledger identity mismatch")
    pending = plan["pending_calls"]
    report = {
        "mode": "offline_preview",
        "api_calls": 0,
        "planned_calls": planned,
        "total_calls": args.total_calls,
        "completed_calls": None if pending is None else args.total_calls - pending,
        "pending_calls": pending,
        "maximum_pln": plan["maximum_pln"],
        "remaining_pln": plan["remaining_pln"],
        "requires_reconciliation": plan["requires_reconciliation"],
        "budget_ready": plan["budget_ready"],
        "pin": plan["pin"],
        "identity": plan["identity"],
    }
    return report, budget, plan_options


def _report(args: argparse.Namespace) -> dict:
    report, _, _ = _prepare(args)
    return report


def _write_report(args: argparse.Namespace, report: dict) -> None:
    data = json.dumps(report, indent=2, allow_nan=False) + "\n"
    _check_checkpoint(args.checkpoint)
    fd = os.open(args.output, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())


def main(argv: list[str] | None = None) -> int:
    args = _arguments(argv)
    try:
        args.output = _private_path(args.output, optional=True)
        args.checkpoint = _private_path(args.checkpoint, optional=True)
        report = _report(args)
        _write_report(args, report)
    except Exception:
        print(
            "Offline preview failed. Check private paths, freeze and ledger.",
            file=sys.stderr,
        )
        return 1
    print(json.dumps({k: v for k, v in report.items() if k != "identity"}))
    return 0 if report["budget_ready"] else 3


if __name__ == "__main__":
    raise SystemExit(main())
