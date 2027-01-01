import hashlib
import json
import os
import shutil
import stat
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from scientific_benchmark import (
    benchmark_runner,
    freeze,
    operator_preview,
    operator_run,
)
from src.editorial_pipeline.screening.budget_controller import BudgetController
from src.editorial_pipeline.screening.external_methodology import (
    ExternalMethodologyService,
)
from src.editorial_pipeline.screening.llm_models import LLMAssessmentResponse
from src.editorial_pipeline.screening.llm_provider_openai import OpenAIProvider
from src.editorial_pipeline.screening_models import AssessmentStatus
from tests.sdk_stub import install_raw_response

REAL_RUN = benchmark_runner.run
REAL_ASSESS = ExternalMethodologyService.assess
REAL_PROVIDER_ASSESS = OpenAIProvider.assess_with_usage


@pytest.fixture
def options(tmp_path, monkeypatch):
    root = tmp_path / "repo"
    folder = root / "scientific_benchmark"
    folder.mkdir(parents=True)
    (root / "docs").mkdir()
    (root / "docs/SCIENTIFIC_BENCHMARK_VALIDATION_PROTOCOL.md").write_bytes(
        b"# Protocol v1"
    )
    (folder / "evaluation.py").write_bytes(b"# evaluator")
    refs = []
    for split in ("development", "test"):
        block = dict(block_id="b001", section="methods", text="Fixture content.")
        cases = [dict(case_id=split, blocks=[block])]
        (folder / f"{split}_cases.json").write_bytes(json.dumps(cases).encode())
        refs.append(dict(case_id=split, split=split, expected_class="no_issue"))
    (folder / "ground_truth.json").write_bytes(json.dumps(refs).encode())
    monkeypatch.setattr(benchmark_runner, "ROOT", folder)
    monkeypatch.setattr(freeze, "ROOT", root)
    monkeypatch.setattr(freeze, "revision", lambda root: "a" * 40)

    def forbidden(*args, **kwargs):
        pytest.fail("Execution is forbidden in operator preview")

    monkeypatch.setattr(benchmark_runner, "run", forbidden)
    monkeypatch.setattr(ExternalMethodologyService, "assess", forbidden)
    monkeypatch.setattr(OpenAIProvider, "assess_with_usage", forbidden)
    monkeypatch.setattr(
        "src.editorial_pipeline.screening.llm_provider_openai.OpenAI", forbidden
    )
    manifest = tmp_path / "manifest.json"
    ledger = tmp_path / "budget.sqlite3"
    # Pin once at synthetic provisioning, before tests select or replace a file.
    provisioned = BudgetController(ledger, operator_preview.BUDGET)
    return {
        "manifest": manifest,
        "manifest-pin": freeze.create(root, manifest, "fixture"),
        "ledger": ledger,
        "expected-ledger-id": provisioned.ledger_id,
        "expected-ledger-path-sha256": hashlib.sha256(
            str(ledger.resolve()).encode("utf-8")
        ).hexdigest(),
        "checkpoint": tmp_path / "checkpoint.json",
        "output": tmp_path / "preview.json",
        "split": "development",
        "repeats": 3,
        "total-calls": 2,
        "max-pln": "1.000560",
    }


def invoke(options, *extra):
    argv = [arg for name, value in options.items() for arg in (f"--{name}", str(value))]
    return operator_preview.main([*argv, *extra])


@pytest.mark.parametrize("split", ["development", "test"])
def test_offline_preview(options, split, monkeypatch, capsys):
    options["split"] = split
    before = options["ledger"].read_bytes()
    original = benchmark_runner.preview

    def inspect_service(service, **kwargs):
        assert not service._registry.approvals
        assert type(service._provider._client) is object
        assert kwargs["max_pln"] == Decimal("1.000560")
        return original(service, **kwargs)

    monkeypatch.setattr(benchmark_runner, "preview", inspect_service)
    assert invoke(options) == 0
    raw = options["output"].read_text()
    report = json.loads(raw)
    identity = report.pop("identity")
    assert identity["split"] == split
    assert identity["manifest_sha256"] == options["manifest-pin"]
    assert identity["max_pln"] == "1.000560"
    settings = identity["experiment_settings"]
    assert settings["budget"]["ledger_id"] == options["expected-ledger-id"]
    assert (
        settings["budget"]["ledger_path_sha256"]
        == options["expected-ledger-path-sha256"]
    )
    assert settings["provider"]["reasoning_effort"] == "medium"
    assert settings["provider"]["timeout_seconds"] == 120.0
    assert (
        report
        == json.loads(capsys.readouterr().out)
        == {
            "mode": "offline_preview",
            "api_calls": 0,
            "planned_calls": 3,
            "total_calls": 2,
            "completed_calls": 0,
            "pending_calls": 2,
            "maximum_pln": "1.000560",
            "remaining_pln": "100",
            "requires_reconciliation": False,
            "budget_ready": True,
            "pin": benchmark_runner.plan_pin(identity),
        }
    )
    assert "Fixture content" not in raw and "no_issue" not in raw
    assert options["ledger"].read_bytes() == before
    assert not options["checkpoint"].exists()
    assert invoke(options) == 1
    assert options["output"].read_text() == raw


@pytest.mark.parametrize("cap", [1, 2])
def test_verified_completion_and_missing_guard(options, tmp_path, cap):
    options["total-calls"] = cap
    assert invoke(options) == 0
    initial = json.loads(options["output"].read_bytes())
    budget = BudgetController.open_existing(options["ledger"], operator_preview.BUDGET)
    reservation = budget.reserve(
        input_tokens=20000, attempt=(initial["pin"], "development", 1)
    )
    budget.begin_dispatch(reservation)
    cost = budget.settle(reservation, input_tokens=100, output_tokens=10)
    record = dict(
        case_id="development",
        run=1,
        status="completed",
        execution={"resolved_model_id": "fixture"},
        reservation_id=reservation.reservation_id,
        estimated_cost_pln=str(cost),
    )
    checkpoint = options["checkpoint"]
    raw = json.dumps(dict(identity=initial["identity"], records=[record])).encode()
    checkpoint.write_bytes(raw)
    options["output"] = tmp_path / "blocked.json"
    assert invoke(options) == 3
    blocked = json.loads(options["output"].read_bytes())
    assert blocked["pending_calls"] is blocked["completed_calls"] is None
    assert not blocked["budget_ready"]
    guard = tmp_path / "checkpoint.json.guard"
    guard.write_text(json.dumps([initial["pin"], freeze.digest(raw)]))
    options["output"] = tmp_path / "resume.json"
    assert invoke(options) == (3 if cap == 1 else 0)
    resume = json.loads(options["output"].read_bytes())
    assert resume["pin"] == initial["pin"]
    assert resume["completed_calls"] == 1
    assert resume["pending_calls"] == cap - 1
    assert resume["budget_ready"] is (cap == 2)
    assert checkpoint.read_bytes() == raw


def test_exclusive_report_creation(options, monkeypatch):
    original = benchmark_runner.preview

    def competing_writer(*args, **kwargs):
        plan = original(*args, **kwargs)
        options["output"].write_bytes(b"already present")
        return plan

    monkeypatch.setattr(benchmark_runner, "preview", competing_writer)
    assert invoke(options) == 1
    assert options["output"].read_bytes() == b"already present"


@pytest.mark.parametrize("suffix", [".lock", ".tmp", ".guard.tmp"])
def test_writer_appears_during_preview(options, monkeypatch, suffix):
    original = benchmark_runner.preview
    companion = Path(str(options["checkpoint"]) + suffix)

    def competing_writer(*args, **kwargs):
        plan = original(*args, **kwargs)
        assert plan["budget_ready"]
        companion.write_bytes(b"writer state")
        return plan

    monkeypatch.setattr(benchmark_runner, "preview", competing_writer)
    assert invoke(options) == 1
    assert not options["output"].exists()
    assert companion.read_bytes() == b"writer state"


@pytest.mark.parametrize("key", ["expected-ledger-id", "expected-ledger-path-sha256"])
def test_ledger_pins_required(options, key):
    del options[key]
    with pytest.raises(SystemExit) as exc:
        invoke(options)
    assert exc.value.code == 2
    assert not options["output"].exists()


@pytest.mark.parametrize("change", ["moved", "replaced"])
def test_unexpected_ledger_rejected_before_preview(
    options, tmp_path, change, monkeypatch
):
    ledger = options["ledger"]
    other = tmp_path / "other.sqlite3"
    if change == "moved":
        shutil.copyfile(ledger, other)
        options["ledger"] = other
        monkeypatch.setattr(
            BudgetController,
            "open_existing",
            lambda *a: pytest.fail("Wrong path opened"),
        )
    else:
        BudgetController(other, operator_preview.BUDGET)
        other.replace(ledger)
    monkeypatch.setattr(
        benchmark_runner, "preview", lambda *a, **kw: pytest.fail("Unexpected ledger")
    )
    before = options["ledger"].read_bytes()
    assert invoke(options) == 1
    assert not options["output"].exists()
    assert options["ledger"].read_bytes() == before


@pytest.mark.parametrize("key", ["manifest", "ledger", "checkpoint", "guard"])
def test_directory_rejected_before_freeze(options, tmp_path, key, monkeypatch):
    if key == "guard":
        (tmp_path / "checkpoint.json.guard").mkdir()
    else:
        options[key] = tmp_path
    monkeypatch.setattr(
        freeze, "verify", lambda *a: pytest.fail("Invalid file accepted")
    )
    assert invoke(options) == 1
    assert not options["output"].exists()


@pytest.mark.parametrize("field", ["ledger_id", "ledger_path_sha256"])
def test_unexpected_report_identity(options, monkeypatch, field):
    original = benchmark_runner.preview

    def changed_identity(*args, **kwargs):
        plan = original(*args, **kwargs)
        plan["identity"]["experiment_settings"]["budget"][field] = "unexpected"
        return plan

    monkeypatch.setattr(benchmark_runner, "preview", changed_identity)
    assert invoke(options) == 1
    assert not options["output"].exists()


@pytest.mark.parametrize("key", ["manifest", "ledger", "checkpoint", "guard", "output"])
def test_symlink_rejected_before_freeze(options, tmp_path, key, monkeypatch):
    # Simulate lstat even on Windows hosts without symlink privileges.
    link = tmp_path / "checkpoint.json.guard" if key == "guard" else options[key]
    original = Path.lstat

    def linked_path(path):
        if path == link:
            return os.stat_result((stat.S_IFLNK,) + (0,) * 9)
        return original(path)

    monkeypatch.setattr(Path, "lstat", linked_path)
    monkeypatch.setattr(freeze, "verify", lambda *a: pytest.fail("Symlink accepted"))
    assert invoke(options) == 1
    assert not options["output"].exists()


@pytest.mark.skipif(not hasattr(os, "mkfifo"), reason="POSIX FIFO")
def test_fifo_checkpoint_rejected(options, monkeypatch):
    os.mkfifo(options["checkpoint"])
    monkeypatch.setattr(freeze, "verify", lambda *a: pytest.fail("FIFO accepted"))
    assert invoke(options) == 1
    assert not options["output"].exists()


@pytest.mark.parametrize(
    "name",
    [
        "NUL.json",
        "COM1",
        "aux .txt",
        "LPT².log",
        "CONOUT$",
        r"\\.\pipe\demo",
        r"\\?\C:\private\report.json",
        r"\??\GLOBALROOT\Device\HarddiskVolume1",
        r"folder\CON\file",
        "file:stream",
    ],
)
def test_windows_device_paths_rejected_before_io(name, monkeypatch):
    monkeypatch.setattr(Path, "lstat", lambda *a: pytest.fail("Device path accessed"))
    with pytest.raises(ValueError, match="Invalid private file"):
        operator_preview._private_path(Path(name), optional=True)


@pytest.mark.parametrize(
    ("raw", "exit_code"), [(b'{"private":', 3), (b'{"private":1}', 1)]
)
def test_malformed_checkpoint(options, raw, exit_code, capsys):
    options["checkpoint"].write_bytes(raw)
    assert invoke(options) == exit_code
    assert options["checkpoint"].read_bytes() == raw
    captured = capsys.readouterr()
    assert "private" not in captured.out
    assert raw.decode() not in captured.err
    if exit_code == 3:
        report = json.loads(options["output"].read_bytes())
        assert report["pending_calls"] is report["completed_calls"] is None
        assert not report["budget_ready"]
    else:
        assert not options["output"].exists()


@pytest.mark.parametrize("reason", ["ceiling", "reconciliation", "balance"])
def test_blocked_budget(options, reason):
    budget = BudgetController.open_existing(options["ledger"], operator_preview.BUDGET)
    if reason == "ceiling":
        options["max-pln"] = "1.000559"
    elif reason == "reconciliation":
        budget.begin_dispatch(budget.reserve(input_tokens=100))
    else:
        budget.reserve(input_tokens=7_200_000)
    assert invoke(options) == 3
    report = json.loads(options["output"].read_bytes())
    assert report["requires_reconciliation"] == (reason == "reconciliation")
    assert not report["budget_ready"]
    assert report["pending_calls"] == 2


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("split", "other"),
        ("repeats", "0"),
        ("total-calls", "-1"),
        ("max-pln", "NaN"),
        ("max-pln", "Infinity"),
        ("max-pln", "0"),
        ("max-pln", "-1"),
        ("manifest-pin", "bad"),
        ("expected-ledger-id", "bad"),
        ("expected-ledger-id", "a" * 32),
        ("expected-ledger-path-sha256", "bad"),
    ],
)
def test_invalid_arguments(options, key, value):
    options[key] = value
    with pytest.raises(SystemExit) as exc:
        invoke(options)
    assert exc.value.code == 2
    assert not options["output"].exists()


def test_no_execution_flag(options, capsys):
    with pytest.raises(SystemExit):
        invoke(options, "--live", "private-value")
    assert "private-value" not in capsys.readouterr().err
    assert not options["output"].exists()


@pytest.mark.parametrize(
    "problem",
    [
        "pin",
        "missing",
        "legacy",
        "changed",
        "cap",
        "size",
        "lock",
        "temporary",
        "sidecar",
        "repo",
        "checkpoint",
        "guard",
    ],
)
def test_fail_closed(options, problem, tmp_path, capsys):
    if problem == "pin":
        options["manifest-pin"] = "0" * 64
    elif problem == "missing":
        options["ledger"] = tmp_path / "missing.sqlite3"
    elif problem == "legacy":
        options["ledger"].write_bytes(b"")
    elif problem == "changed":
        (benchmark_runner.ROOT / "development_cases.json").write_bytes(b"[]")
    elif problem == "cap":
        options["total-calls"] = 4
    elif problem == "size":
        options["repeats"] = 100001
    elif problem == "lock":
        (tmp_path / "checkpoint.json.lock").touch()
    elif problem == "temporary":
        (tmp_path / "checkpoint.json.guard.tmp").touch()
    elif problem == "sidecar":
        options["output"] = tmp_path / "budget.sqlite3-wal"
    elif problem == "repo":
        options["output"] = freeze.ROOT / "report.json"
    elif problem == "checkpoint":
        options["output"] = options["checkpoint"]
    elif problem == "guard":
        options["output"] = tmp_path / "checkpoint.json.guard"
    before = set(tmp_path.rglob("*"))
    assert invoke(options) == 1
    assert set(tmp_path.rglob("*")) == before
    assert not options["output"].exists()
    assert str(tmp_path) not in capsys.readouterr().err
    if problem == "legacy":
        assert options["ledger"].read_bytes() == b""


@pytest.fixture
def approved_batch(options, monkeypatch, tmp_path):
    monkeypatch.setenv("OPENAI_API_KEY", "synthetic-credential-for-mock-only")
    for key in ("CI", "GITHUB_ACTIONS", "OPENAI_LOG"):
        monkeypatch.delenv(key, raising=False)
    assert invoke(options) == 0
    report = json.loads(options["output"].read_text())
    options.update(
        {
            "output": tmp_path / "batch1.json",
            "approved-pin": report["pin"],
            "expected-completed": 0,
            "max-calls": 1,
        }
    )
    return options


def invoke_live(options, *, execute=True):
    argv = [arg for name, value in options.items() for arg in (f"--{name}", str(value))]
    return operator_run.main([*argv, *(["--execute"] if execute else [])])


def test_live_requires_explicit_execute(approved_batch):
    with pytest.raises(SystemExit) as exc:
        invoke_live(approved_batch, execute=False)
    assert exc.value.code == 2
    assert not approved_batch["output"].exists()


@pytest.mark.parametrize("env", ["CI", "GITHUB_ACTIONS", "OPENAI_LOG"])
def test_live_denied_environment(approved_batch, monkeypatch, env):
    monkeypatch.setenv(env, "")
    assert invoke_live(approved_batch) == 1
    assert not approved_batch["output"].exists()


@pytest.mark.parametrize(
    ("key", "value"),
    [("approved-pin", "0" * 64), ("expected-completed", 1), ("max-calls", 3)],
)
def test_live_denied_wrong_scope(approved_batch, key, value, capsys):
    approved_batch[key] = value
    assert invoke_live(approved_batch) == 1
    assert not approved_batch["output"].exists()
    assert not approved_batch["checkpoint"].exists()
    assert str(approved_batch["ledger"]) not in capsys.readouterr().err


@pytest.fixture
def mock_live_sdk(monkeypatch):
    monkeypatch.setattr(benchmark_runner, "run", REAL_RUN)
    monkeypatch.setattr(ExternalMethodologyService, "assess", REAL_ASSESS)
    monkeypatch.setattr(OpenAIProvider, "assess_with_usage", REAL_PROVIDER_ASSESS)
    clients = []
    parse = Mock(
        return_value=SimpleNamespace(
            status="completed",
            model="test-model-snapshot",
            id="resp_mock",
            output_parsed=LLMAssessmentResponse(
                status=AssessmentStatus.NO_ISSUES_DETECTED, assessed_block_ids=("b001",)
            ),
            usage=SimpleNamespace(input_tokens=100, output_tokens=10),
        )
    )

    parse.list_models = Mock(
        return_value=SimpleNamespace(data=[SimpleNamespace(id="gpt-6.2-sol")])
    )

    class SDK:
        def __init__(self, *, timeout, max_retries, base_url, http_client):
            self.timeout = timeout
            self.max_retries = max_retries
            self.base_url = base_url
            self._client = http_client
            self.models = SimpleNamespace(list=parse.list_models)
            self.responses = SimpleNamespace(parse=parse)
            install_raw_response(self.responses)
            clients.append(self)

        def close(self):
            self._client.close()

    monkeypatch.setattr(
        "src.editorial_pipeline.screening.llm_provider_openai.OpenAI", SDK
    )
    return parse, clients


def test_live_batch_resume_and_replay(approved_batch, mock_live_sdk, capsys, tmp_path):
    parse, clients = mock_live_sdk
    assert invoke_live(approved_batch) == 0
    receipt = json.loads(approved_batch["output"].read_text())
    assert receipt["model_list_verified"] is True
    assert receipt["api_calls"] == 0  # Receipt is a pre-dispatch snapshot.
    assert receipt["approved_batch_max_calls"] == 1
    assert receipt["approved_start_completed_calls"] == 0
    assert parse.call_count == 1
    assert clients[0]._client.is_closed
    assert '"run_status": "paused"' in capsys.readouterr().out
    approved_batch["output"] = tmp_path / "batch2.json"
    assert invoke_live(approved_batch) == 1  # Cannot replay starting count zero.
    assert parse.call_count == 1
    assert not approved_batch["output"].exists()
    approved_batch["expected-completed"] = 1
    assert invoke_live(approved_batch) == 0
    assert parse.call_count == 2
    assert clients[1]._client.is_closed
    assert '"run_status": "completed"' in capsys.readouterr().out
    approved_batch["output"] = tmp_path / "batch3.json"
    assert invoke_live(approved_batch) == 1
    assert parse.call_count == 2


def test_live_failure_stops_and_sanitizes(approved_batch, mock_live_sdk, capsys):
    parse, clients = mock_live_sdk
    parse.side_effect = RuntimeError("private payload")
    assert invoke_live(approved_batch) == 3
    assert parse.call_count == 1
    assert clients[0]._client.is_closed
    state = json.loads(approved_batch["checkpoint"].read_text())
    assert state["run_status"] == "stopped"
    assert state["records"][0]["status"] == "unresolved"
    assert "private payload" not in capsys.readouterr().out
    assert "private payload" not in json.dumps(state)


@pytest.mark.parametrize(
    "key", [None, "", "v", "x" * 24 + " ", "ą" * 24, "x" * 20 + "\n"]
)
def test_bad_key_no_receipt_or_reservation(approved_batch, monkeypatch, capsys, key):
    if key is None:
        monkeypatch.delenv("OPENAI_API_KEY")
    else:
        monkeypatch.setenv("OPENAI_API_KEY", key)
    before = approved_batch["ledger"].read_bytes()
    assert invoke_live(approved_batch) == 2
    assert "Invalid local API key format" in capsys.readouterr().err
    assert approved_batch["ledger"].read_bytes() == before
    assert not approved_batch["output"].exists()
    assert not approved_batch["checkpoint"].exists()


@pytest.fixture
def incident(approved_batch, mock_live_sdk, tmp_path):
    mock_live_sdk[0].side_effect = RuntimeError("private")
    a = approved_batch
    assert invoke_live(a) == 3
    owner = tmp_path / "owner.json"
    owner.write_text(
        json.dumps(
            {
                "ledger_id": a["expected-ledger-id"],
                "ledger_path_sha256": a["expected-ledger-path-sha256"],
                "decision": "OWNER_REENROLLED_B",
                "api_authorized": False,
                "prior_plan_resume": False,
                "original_identity_verified": False,
            }
        )
    )
    args = SimpleNamespace(
        ledger=a["ledger"],
        checkpoint=a["checkpoint"],
        receipt=a["output"],
        owner=owner,
        archive=tmp_path / "archive",
        evidence=None,
        approve=None,
        actual_pln=None,
    )
    return args, a["approved-pin"], freeze.digest(owner.read_bytes())


@pytest.mark.parametrize("amount", ["0.000000", "0.003212", "1.000000"])
def test_offline_resolution(incident, amount, capsys, approved_batch):
    import sqlite3

    from scientific_benchmark import reconcile

    a, pin, owner = incident
    original = a.checkpoint.read_bytes()
    before = a.ledger.read_bytes()
    reconcile.run(*incident)
    assert a.ledger.read_bytes() == before
    assert (a.archive / a.ledger.name).read_bytes() == before
    a.evidence = a.owner.parent / "evidence"
    a.evidence.write_text("synthetic verified receipt")
    a.actual_pln = amount
    reconcile.run(*incident)
    digest = capsys.readouterr().out.split()[-1]
    assert len(digest) == 64 and a.ledger.read_bytes() == before
    a.approve = digest
    a.evidence.write_text("changed")
    with pytest.raises(ValueError):
        reconcile.run(*incident)
    assert a.ledger.read_bytes() == before
    a.evidence.write_text("synthetic verified receipt")
    reconcile.run(*incident)
    assert a.checkpoint.read_bytes() == original
    with sqlite3.connect(a.ledger) as db:
        assert db.execute(
            "SELECT original_status,actual_pln,decision_sha256 FROM budget_reconciliations"
        ).fetchall() == [("uncertain", amount, digest)]
        assert db.execute(
            "SELECT status,actual_pln,dispatch_started,actual_input_tokens FROM budget_entries"
        ).fetchall() == [("settled", amount, 1, None)]
    db.close()
    assert BudgetController.open_existing(
        a.ledger, operator_preview.BUDGET
    ).availability()[1] == (Decimal(amount) > Decimal("0.500280"))
    with pytest.raises(ValueError):
        reconcile.run(*incident)
    approved_batch["output"] = a.owner.parent / "new-receipt.json"
    assert invoke_live(approved_batch) == 1
    assert not approved_batch["output"].exists()


@pytest.mark.parametrize(
    "problem",
    [
        "pin",
        "digest",
        "receipt",
        "checkpoint",
        "guard",
        "sidecar",
        "lock",
        "attempt",
        "approved",
        "linked",
    ],
)
def test_incident_rejects_mismatch(incident, problem):
    import sqlite3

    from scientific_benchmark import reconcile

    a, pin, digest = incident
    if problem == "pin":
        pin = "0" * 64
    if problem == "digest":
        digest = "0" * 64
    if problem == "receipt":
        a.receipt.write_text("{}")
    if problem == "checkpoint":
        a.checkpoint.write_text("{}")
    if problem == "guard":
        a.checkpoint.with_suffix(".json.guard").write_text("[]")
    if problem == "sidecar":
        a.ledger.with_suffix(".sqlite3-wal").touch()
    if problem == "lock":
        a.checkpoint.with_suffix(".json.lock").touch()
    if problem == "approved":
        a.approve = "0" * 64
    if problem == "linked":
        a.ledger.with_suffix(".copy").hardlink_to(a.ledger)
    if problem == "attempt":
        with sqlite3.connect(a.ledger) as db:
            db.execute("UPDATE benchmark_attempts SET repetition=2")
        db.close()
    before = a.ledger.read_bytes()
    with pytest.raises((ValueError, KeyError)):
        reconcile.run(a, pin, digest)
    assert a.ledger.read_bytes() == before
    assert not a.archive.exists()


def test_reconcile_cli_backup_only(incident, monkeypatch, capsys):
    import sys

    from scientific_benchmark import reconcile

    a, pin, digest = incident
    argv = [
        s
        for k in ("checkpoint", "receipt", "owner", "ledger", "archive")
        for s in ("--" + k, str(getattr(a, k)))
    ]
    for name in ("CI", "GITHUB_ACTIONS", "OPENAI_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr(
        reconcile.getpass, "getpass", Mock(side_effect=[pin, digest, pin, digest])
    )
    assert reconcile.main(argv) == 0
    assert reconcile.main(argv) == 1
    output = capsys.readouterr()
    assert pin not in output.out + output.err
    assert "backup verified" in output.out
    assert "STOP" in output.err


def test_reconcile_transaction_rollback(incident):
    import sqlite3

    from scientific_benchmark import reconcile

    a, pin, digest = incident
    with sqlite3.connect(a.ledger) as db:
        db.execute(
            "CREATE TRIGGER fail BEFORE UPDATE ON budget_entries BEGIN SELECT RAISE(ABORT,'stop'); END"
        )
    db.close()
    raw, key, _, _ = reconcile.inspect(a, pin, digest)
    budget = BudgetController.open_existing(a.ledger, operator_preview.BUDGET)
    with pytest.raises(sqlite3.IntegrityError):
        budget.reconcile_uncertain(
            plan_pin=key[0],
            case_id=key[1],
            repetition=key[2],
            reservation_id=key[3],
            ledger_sha256=freeze.digest(raw[a.ledger.name]),
            evidence_sha256="b" * 64,
            decision_sha256="c" * 64,
            actual_pln="0.000000",
        )
    with sqlite3.connect(a.ledger) as db:
        assert not db.execute(
            "SELECT name FROM sqlite_master WHERE name='budget_reconciliations'"
        ).fetchall()
        assert db.execute(
            "SELECT status,actual_pln FROM budget_entries"
        ).fetchall() == [("uncertain", None)]
    db.close()


def test_development_retained_set_with_resume(approved_batch, mock_live_sdk, tmp_path):
    """Simulate a separate development allocation with an isolated fake SDK."""
    options = approved_batch
    folder = benchmark_runner.ROOT
    source = Path(__file__).resolve().parents[1] / "scientific_benchmark"
    shutil.copyfile(
        source / "development_cases.json", folder / "development_cases.json"
    )
    cases = json.loads((folder / "development_cases.json").read_bytes())
    total = len(cases) * 3
    assert total == 57
    # No production labels or test cases are needed by the mock plan.
    refs = [
        {"case_id": c["case_id"], "split": "development", "expected_class": "no_issue"}
        for c in cases
    ]
    refs.append({"case_id": "test", "split": "test", "expected_class": "no_issue"})
    (folder / "ground_truth.json").write_text(json.dumps(refs))
    manifest = tmp_path / "development-manifest.json"
    options.update(
        {
            "manifest": manifest,
            "manifest-pin": freeze.create(freeze.ROOT, manifest, "mock"),
            "total-calls": total,
            "max-pln": "28.515960",
            "max-calls": 2,
            "checkpoint": tmp_path / "mock-development.json",
        }
    )
    preview = {
        k: v
        for k, v in options.items()
        if k not in ("approved-pin", "expected-completed", "max-calls")
    }
    preview["output"] = tmp_path / "fresh.json"
    assert invoke(preview) == 0
    report = json.loads(preview["output"].read_bytes())
    assert report["pending_calls"] == total
    options["approved-pin"] = report["pin"]
    assert invoke_live(options) == 0
    state = json.loads(options["checkpoint"].read_bytes())
    assert state["run_status"] == "paused" and state["stop_reason"] == "batch_limit"
    assert [(r["case_id"], r["run"], r["status"]) for r in state["records"]] == [
        ("M001", 1, "completed"),
        ("M001", 2, "completed"),
    ]
    assert mock_live_sdk[0].call_count == 2

    # Resume only this synthetic allocation, using a fresh receipt per batch.
    for start in range(2, total, 2):
        options["expected-completed"] = start
        options["max-calls"] = min(2, total - start)
        options["output"] = tmp_path / f"receipt-{start}.json"
        assert invoke_live(options) == 0
        receipt = json.loads(options["output"].read_bytes())
        assert receipt["approved_start_completed_calls"] == start
        assert receipt["pin"] == report["pin"]
        state = json.loads(options["checkpoint"].read_bytes())
        end = min(start + 2, total)
        assert len(state["records"]) == mock_live_sdk[0].call_count == end
        assert state["run_status"] == ("completed" if end == total else "paused")

    assert [(r["case_id"], r["run"], r["status"]) for r in state["records"]] == [
        (case["case_id"], run, "completed") for case in cases for run in range(1, 4)
    ]
    options["expected-completed"] = total
    options["output"] = tmp_path / "extra.json"
    assert invoke_live(options) == 1
    assert not options["output"].exists()
    assert mock_live_sdk[0].call_count == total
    assert all(client._client.is_closed for client in mock_live_sdk[1])


def test_recover_decision_cli(incident, monkeypatch, capsys):
    import sqlite3
    import sys

    from scientific_benchmark import reconcile

    a, pin, owner = incident
    for name in ("CI", "GITHUB_ACTIONS", "OPENAI_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True)

    def invoke_cli(argv):
        monkeypatch.setattr(
            reconcile.getpass, "getpass", Mock(side_effect=[pin, owner])
        )
        return reconcile.main(argv)

    argv = [
        item
        for name in ("checkpoint", "receipt", "owner", "ledger", "archive")
        for item in ("--" + name, str(getattr(a, name)))
    ]
    before = a.ledger.read_bytes()
    checkpoint = a.checkpoint.read_bytes()
    assert invoke_cli(argv) == 0
    evidence = a.owner.parent / "proof.txt"
    evidence.write_text("synthetic receipt")
    argv += ["--evidence", str(evidence), "--actual-pln", "0.003212"]
    assert invoke_cli(argv) == 0
    digest = capsys.readouterr().out.split()[-1]
    approved = argv + ["--approve", digest]
    recovery = approved + ["--recover-decision"]
    assert invoke_cli(recovery) == 1
    with monkeypatch.context() as patch:
        fail = Mock(side_effect=OSError("interrupted before settlement"))
        patch.setattr(BudgetController, "reconcile_uncertain", fail)
        assert invoke_cli(approved) == 1
        fail.assert_called_once()
    decision = a.archive / "owner-decision.json"
    original = decision.read_bytes()
    assert hashlib.sha256(original).hexdigest() == digest
    assert invoke_cli(approved) == 1
    assert invoke_cli(argv + ["--recover-decision"]) == 1
    decision.write_bytes(original[:-1])
    assert invoke_cli(recovery) == 1
    assert decision.read_bytes() == original[:-1]
    decision.write_bytes(original)
    assert a.ledger.read_bytes() == before
    assert invoke_cli(recovery) == 0
    assert invoke_cli(recovery) == 1
    assert decision.read_bytes() == original
    assert a.checkpoint.read_bytes() == checkpoint
    with sqlite3.connect(a.ledger) as db:
        assert db.execute(
            "SELECT decision_sha256,actual_pln FROM budget_reconciliations"
        ).fetchall() == [(digest, "0.003212")]
    db.close()


def test_reconciliation_backup_rejects_git_archive(incident):
    from scientific_benchmark import reconcile

    args, pin, digest = incident
    repo = args.archive.parent / "other"
    repo.mkdir()
    (repo / ".git").mkdir()
    args.archive = repo / "archive"
    before = args.ledger.read_bytes()
    with pytest.raises(ValueError, match="outside Git"):
        reconcile.run(args, pin, digest)
    assert not args.archive.exists()
    assert args.ledger.read_bytes() == before


def test_m27_full_retention(incident, capsys):
    import sqlite3
    from contextlib import closing

    from scientific_benchmark import reconcile
    from src.editorial_pipeline.screening.budget_controller import BudgetError

    a, pin, owner = incident
    budget = BudgetController.open_existing(a.ledger, operator_preview.BUDGET)
    before, blocked = budget.availability()
    assert blocked
    original = a.checkpoint.read_bytes()
    reconcile.run(*incident)
    a.retain_full = True
    a.actual_pln = "0.000000"
    with pytest.raises(ValueError):
        reconcile.run(*incident)
    a.actual_pln = None
    a.evidence = a.owner
    with pytest.raises(ValueError):
        reconcile.run(*incident)
    a.evidence = None
    reconcile.run(*incident)
    digest = capsys.readouterr().out.split()[-1]
    assert len(digest) == 64 and budget.availability() == (before, True)
    a.approve = "0" * 64
    with pytest.raises(ValueError):
        reconcile.run(*incident)
    a.approve = digest
    reconcile.run(*incident)
    assert a.checkpoint.read_bytes() == original
    assert budget.availability() == (before, False)
    with closing(sqlite3.connect(a.ledger)) as db:
        assert db.execute(
            "SELECT retained_pln,decision_sha256,owner_sha256 FROM budget_retentions"
        ).fetchall() == [("0.500280", digest, owner)]
        assert db.execute(
            "SELECT status,actual_pln FROM budget_entries"
        ).fetchall() == [("uncertain", None)]
    with pytest.raises(ValueError):
        reconcile.run(*incident)
    with pytest.raises(BudgetError, match="cannot resume"):
        budget.reserve(input_tokens=100, attempt=(pin, "other", 1))
    second = budget.reserve(input_tokens=100, attempt=("f" * 64, "other", 1))
    budget.begin_dispatch(second)
    budget.mark_uncertain(second)
    assert budget.availability()[1]
    with pytest.raises(BudgetError):
        budget.reserve(input_tokens=100)


def test_m27_changed_checkpoint_after_proposal(incident, capsys):
    from scientific_benchmark import reconcile

    a, _, _ = incident
    reconcile.run(*incident)
    a.retain_full = True
    reconcile.run(*incident)
    a.approve = capsys.readouterr().out.split()[-1]
    before = a.ledger.read_bytes()
    a.checkpoint.write_bytes(a.checkpoint.read_bytes() + b" ")
    with pytest.raises(ValueError):
        reconcile.run(*incident)
    assert a.ledger.read_bytes() == before
    assert not (a.archive / "owner-decision.json").exists()


@pytest.mark.parametrize("reason", ["missing", "denied"])
def test_access_failure_before_reservation(
    approved_batch, mock_live_sdk, capsys, reason
):
    parse, clients = mock_live_sdk
    parse.list_models.return_value = SimpleNamespace(data=[])
    if reason == "denied":
        parse.list_models.side_effect = RuntimeError("sensitive provider message")
    before = approved_batch["ledger"].read_bytes()
    assert invoke_live(approved_batch) == 2
    parse.list_models.assert_called_once_with()
    parse.assert_not_called()
    assert clients[0]._client.is_closed
    assert approved_batch["ledger"].read_bytes() == before
    assert not approved_batch["output"].exists()
    assert not approved_batch["checkpoint"].exists()
    err = capsys.readouterr().err
    assert "Model list check failed" in err and "sensitive" not in err


@pytest.mark.parametrize("prefix", [0, 1])
def test_review_second_incident(
    incident, approved_batch, mock_live_sdk, capsys, tmp_path, prefix
):
    import sqlite3
    from contextlib import closing

    from scientific_benchmark import reconcile
    from src.editorial_pipeline.screening.budget_controller import BudgetError

    a, old_pin, owner = incident
    budget = BudgetController.open_existing(a.ledger, operator_preview.BUDGET)
    reconcile.run(*incident)
    a.retain_full = True
    reconcile.run(*incident)
    a.approve = capsys.readouterr().out.split()[-1]
    reconcile.run(*incident)
    with closing(sqlite3.connect(a.ledger)) as db, db:
        # Simulate the original singleton constraint on the prior decision.
        db.execute("ALTER TABLE budget_retentions RENAME TO temp_rows")
        db.execute("""CREATE TABLE budget_retentions (
            id INTEGER PRIMARY KEY CHECK(id=1),
            reservation_id TEXT NOT NULL UNIQUE REFERENCES budget_entries(reservation_id),
            plan_pin TEXT NOT NULL, case_id TEXT NOT NULL,
            retained_pln TEXT NOT NULL CHECK(retained_pln='0.500280'),
            ledger_sha256 TEXT NOT NULL, owner_sha256 TEXT NOT NULL,
            decision_sha256 TEXT NOT NULL, recorded_utc TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)""")
        db.execute(
            "INSERT INTO budget_retentions SELECT id,reservation_id,plan_pin,case_id,retained_pln,ledger_sha256,owner_sha256,decision_sha256,recorded_utc FROM temp_rows"
        )
        db.execute("DROP TABLE temp_rows")
        prior = db.execute("SELECT * FROM budget_retentions").fetchall()
    options = {
        k: v
        for k, v in approved_batch.items()
        if k not in ("approved-pin", "expected-completed", "max-calls")
    }
    options.update(
        checkpoint=tmp_path / "next.json", output=tmp_path / "next-preview.json"
    )
    assert invoke(options) == 0
    pin = json.loads(options["output"].read_bytes())["pin"]
    assert pin != old_pin
    options.update(
        {
            "approved-pin": pin,
            "expected-completed": 0,
            "max-calls": 2,
            "output": tmp_path / "next-receipt.json",
        }
    )
    parse = mock_live_sdk[0]
    parse.side_effect = [parse.return_value] * prefix + [RuntimeError("private")]
    assert invoke_live(options) == 3
    remaining, blocked = budget.availability()
    assert blocked
    b = SimpleNamespace(**vars(a))
    b.checkpoint, b.receipt, b.archive = (
        options["checkpoint"],
        options["output"],
        tmp_path / "next-archive",
    )
    b.retain_full = False
    b.approve = None
    reconcile.run(b, pin, owner)
    b.retain_full = True
    reconcile.run(b, pin, owner)
    digest = capsys.readouterr().out.split()[-1]
    b.approve = a.approve
    with pytest.raises(ValueError):
        reconcile.run(b, pin, owner)
    assert budget.availability() == (remaining, True)
    b.approve = digest
    reconcile.run(b, pin, owner)
    assert budget.availability() == (remaining, False)
    with closing(sqlite3.connect(a.ledger)) as db:
        assert (
            db.execute(
                "SELECT id,reservation_id,plan_pin,case_id,retained_pln,ledger_sha256,owner_sha256,decision_sha256,recorded_utc FROM budget_retentions WHERE id=1"
            ).fetchall()
            == prior
        )
        assert db.execute(
            "SELECT plan_pin,decision_sha256 FROM budget_retentions WHERE id=2"
        ).fetchall() == [(pin, digest)]
        assert db.execute(
            "SELECT COUNT(*) FROM budget_entries WHERE status='uncertain' AND actual_pln IS NULL"
        ).fetchone() == (2,)
    for stopped in (old_pin, pin):
        with pytest.raises(BudgetError, match="cannot resume"):
            budget.reserve(input_tokens=100, attempt=(stopped, "other", 1))
    with pytest.raises(ValueError):
        reconcile.run(b, pin, owner)
