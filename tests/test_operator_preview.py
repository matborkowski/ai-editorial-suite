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

    class SDK:
        def __init__(self, *, timeout, max_retries, base_url, http_client):
            self.timeout = timeout
            self.max_retries = max_retries
            self.base_url = base_url
            self._client = http_client
            self.responses = SimpleNamespace(parse=parse)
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
