"""Offline recovery tests. All SDK responses use the existing local stub."""

import json
import sqlite3
from unittest.mock import Mock

import pytest

from scientific_benchmark import benchmark_runner as runner
from scientific_benchmark import freeze, source_recovery
from scientific_benchmark.adjudication import prepare
from tests.test_operator_preview import invoke, invoke_live
from tests.test_operator_preview import mock_live_sdk as mock_live_sdk
from tests.test_operator_preview import options as options


@pytest.fixture
def stopped(options, mock_live_sdk, monkeypatch, tmp_path):
    for name in ("CI", "GITHUB_ACTIONS", "OPENAI_LOG"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("OPENAI_API_KEY", "synthetic-credential-for-mock-only")
    options.update(split="test")
    options.update({"total-calls": 3, "max-pln": "1.500840"})
    assert invoke(options) == 0
    pin = json.loads(options["output"].read_text())["pin"]
    live = {"approved-pin": pin, "expected-completed": 0, "max-calls": 1}
    options["output"] = tmp_path / "first.json"
    assert invoke_live(options | live) == 0
    live["expected-completed"] = 1
    options["output"] = tmp_path / "stop.json"
    with monkeypatch.context() as m:
        m.setattr(
            "src.editorial_pipeline.screening.external_methodology.validate_response_against_context",
            Mock(side_effect=ValueError),
        )
        assert invoke_live(options | live) == 3
    original = json.loads(options["checkpoint"].read_bytes())
    assert original["stop_reason"] == "invalid_source"
    options["output"] = tmp_path / "resume.json"
    assert invoke_live(options | live) == 1
    assert mock_live_sdk[0].call_count == 2
    monkeypatch.setattr(freeze, "revision", lambda root: "b" * 40)
    git = Mock()
    git.check_output.return_value = b"scientific_benchmark/operator_run.py\0"
    monkeypatch.setattr(source_recovery, "subprocess", git)
    options.update(
        {"recovery-revision": "b" * 40, "reviewed-stop-pin": runner.plan_pin(original)}
    )
    return options, live, original


def test_resume_preserves_rejection(stopped, mock_live_sdk, tmp_path, capsys):
    options, live, original = stopped
    assert invoke(options) == 0
    preview = json.loads(options["output"].read_text())
    assert preview["pin"] == live["approved-pin"]
    assert preview["pending_calls"] == preview["completed_calls"] == 1
    assert preview["attempted_calls"] == 2
    assert preview["reviewed_invalid_calls"] == 1
    options["output"] = tmp_path / "third.json"
    assert invoke_live(options | live | {"expected-completed": 2}) == 1
    assert invoke_live(options | live | {"max-calls": 2}) == 1
    capsys.readouterr()
    assert invoke_live(options | live) == 0
    summary = json.loads(capsys.readouterr().out)
    assert summary["unresolved_calls"] == 0 and summary["completed_calls"] == 2
    final = json.loads(options["checkpoint"].read_bytes())
    assert original["records"] == final["records"][:2]
    assert [r["status"] for r in prepare(final)] == [
        "completed",
        "invalid_output",
        "completed",
    ]
    options["output"] = tmp_path / "again.json"
    assert invoke_live(options | live) == 1
    assert mock_live_sdk[0].call_count == 3


@pytest.mark.parametrize(
    "problem",
    [
        "revision",
        "pin",
        "scope",
        "ledger",
        "guard",
        "changed",
        "second",
        "provider",
        "unsettled",
        "dataset",
        "dev",
    ],
)
def test_failed_checks_do_not_dispatch(stopped, mock_live_sdk, problem):
    options, live, state = stopped
    if problem == "revision":
        options["recovery-revision"] = "c" * 40
    elif problem == "pin":
        options["reviewed-stop-pin"] = "0" * 64
    elif problem == "scope":
        source_recovery.subprocess.check_output.return_value = b"src/other.py\0"
    elif problem == "ledger":
        with sqlite3.connect(options["ledger"]) as db:
            db.execute("UPDATE budget_entries SET actual_pln='0.99'")
    elif problem == "guard":
        runner._guard_path(options["checkpoint"]).unlink()
    elif problem == "dataset":
        (runner.ROOT / "test_cases.json").write_text("[]")
    elif problem == "dev":
        options["split"] = "development"
    else:
        if problem == "changed":
            state["records"][0]["input_tokens"] += 1
        elif problem == "second":
            state["records"][0]["status"] = "unresolved"
        elif problem == "provider":
            state["records"][-1]["failure"] = "provider_error"
        elif problem == "unsettled":
            state["records"][-1]["phase"] = "reserved"
        if problem != "changed":
            options["reviewed-stop-pin"] = runner.plan_pin(state)
        runner._save_guarded(options["checkpoint"], state, live["approved-pin"])
    assert invoke_live(options | live) == 1
    assert mock_live_sdk[0].call_count == 2
    assert not options["output"].exists()


def test_recheck_original_stop_after_append(stopped):
    options, live, state = stopped
    approval = source_recovery.Recovery(
        options["recovery-revision"], options["reviewed-stop-pin"]
    )
    assert invoke_live(options | live) == 0
    continued = json.loads(options["checkpoint"].read_bytes())
    continued.update(run_status="paused", stop_reason="batch_limit")
    approval.validate(continued, runner.load_cases("test"))
    continued["records"][0]["input_tokens"] += 1
    with pytest.raises(ValueError, match="Reviewed stop mismatch"):
        approval.validate(continued, runner.load_cases("test"))


def test_git_scope_with_real_revisions(tmp_path, monkeypatch):
    import subprocess

    root = tmp_path / "repo"
    root.mkdir()

    def git(*args):
        return subprocess.check_output(
            [
                "git",
                "-C",
                str(root),
                "-c",
                "user.name=Offline Test",
                "-c",
                "user.email=test@example.invalid",
                "-c",
                "commit.gpgsign=false",
                *args,
            ],
            text=True,
        ).strip()

    git("init", "-q")
    git("commit", "-qm", "fixture", "--allow-empty")
    base = git("rev-parse", "HEAD")
    manifest = tmp_path / "manifest.json"
    manifest.write_text(json.dumps({"format": 1, "revision": base, "sha256": {}}))
    pin = freeze.digest(manifest.read_bytes())
    monkeypatch.setattr(freeze, "ROOT", root)
    monkeypatch.setattr(freeze, "snapshot", lambda root: {"sha256": {}})
    (root / "docs").mkdir()
    (root / "docs/TEST_SOURCE_RECOVERY.md").write_text("Recovery")
    git("add", ".")
    git("commit", "-qm", "maintenance")
    approval = source_recovery.Recovery(git("rev-parse", "HEAD"), "0" * 64)
    assert approval.verify_manifest(manifest, pin)["revision"] == base
    (root / "unexpected").write_text("unexpected")
    with pytest.raises(ValueError, match="clean checkout"):
        approval.verify_manifest(manifest, pin)
    git("add", ".")
    git("commit", "-qm", "outside scope")
    with pytest.raises(ValueError, match="outside recovery scope"):
        source_recovery.Recovery(git("rev-parse", "HEAD"), "0" * 64).verify_manifest(
            manifest, pin
        )
