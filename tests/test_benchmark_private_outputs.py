"""Private benchmark outputs must stay outside the checkout and other Git trees."""

import json
from pathlib import Path

import pytest

from scientific_benchmark import (
    adjudication,
    agreement,
    benchmark_runner,
    evaluation,
    freeze,
    report,
)


def _invoke(module, output, monkeypatch):
    # Missing inputs prove the destination is rejected before private data is read.
    src = str(output.parent / "missing-input.json")
    out = str(output)
    argv = {
        agreement: [src, out, "--plan", src],
        adjudication: [src, out],
        evaluation: ["--records", src, "--output", out],
        report: [src, out],
        freeze: ["create", out, "--version", "synthetic", "--review-reconciled"],
    }
    monkeypatch.setattr("sys.argv", [module.__name__, *argv[module]])
    monkeypatch.setattr(freeze, "revision", lambda root: pytest.fail("Started freeze"))
    module.main()


def _link(link, target, *, directory=False):
    try:
        link.symlink_to(target, target_is_directory=directory)
    except NotImplementedError:
        pytest.skip("Symlinks not supported")
    except OSError as exc:
        if getattr(exc, "winerror", None) == 1314:
            pytest.skip("Symlink creation requires Windows privileges")
        raise


@pytest.mark.parametrize(
    "module", [agreement, adjudication, evaluation, report, freeze]
)
@pytest.mark.parametrize("location", ["project", "git", "worktree", "linked"])
def test_private_output_denied_before_processing(
    module, location, tmp_path, monkeypatch
):
    if location == "project":
        folder = Path(__file__).resolve().parents[1]
    else:
        repo = tmp_path / "other"
        folder = repo / "nested"
        folder.mkdir(parents=True)
        if location == "worktree":
            (repo / ".git").write_text("gitdir: ../metadata", encoding="utf-8")
        else:
            (repo / ".git").mkdir()
        if location == "linked":
            _link(tmp_path / "alias", folder, directory=True)
            folder = tmp_path / "alias"
    output = folder / "test-private-destination.json"
    with pytest.raises(ValueError, match="outside Git") as error:
        _invoke(module, output, monkeypatch)
    assert str(output) not in str(error.value)
    assert not output.exists()


@pytest.mark.parametrize(
    "module", [agreement, adjudication, evaluation, report, freeze]
)
def test_existing_output_preserved(module, tmp_path, monkeypatch):
    output = tmp_path / "review.json"
    output.write_bytes(b"existing decision")
    with pytest.raises(FileExistsError):
        _invoke(module, output, monkeypatch)
    assert output.read_bytes() == b"existing decision"


def test_evaluator_private_file_matches_stdout(tmp_path, monkeypatch, capsys):
    truth = tmp_path / "truth.json"
    records = tmp_path / "records.json"
    output = tmp_path / "result.json"
    truth.write_text(
        json.dumps([dict(case_id="A", split="test", expected_class="no_issue")]),
        encoding="utf-8",
    )
    row = dict(case_id="A", run=1, status="not_run", findings=[], adjudicated=True)
    records.write_text(json.dumps([row]), encoding="utf-8")
    argv = [
        "evaluation",
        "--truth",
        str(truth),
        "--records",
        str(records),
        "--repeats",
        "1",
    ]
    monkeypatch.setattr("sys.argv", argv)
    evaluation.main()
    expected = capsys.readouterr().out
    monkeypatch.setattr("sys.argv", [*argv, "--output", str(output)])
    evaluation.main()
    assert capsys.readouterr().out == ""
    assert json.loads(expected)["inputs_verified"] is False
    assert output.read_text(encoding="utf-8") == expected


def test_checkpoint_save_rejects_git(tmp_path):
    (tmp_path / ".git").mkdir()
    output = tmp_path / "checkpoint.json"
    with pytest.raises(ValueError, match="outside Git"):
        benchmark_runner.save(output, {})
    assert not output.exists()
    assert not (tmp_path / "checkpoint.json.tmp").exists()


def test_checkpoint_preserves_pending_temporary_file(tmp_path):
    output = tmp_path / "checkpoint.json"
    pending = tmp_path / "checkpoint.json.tmp"
    pending.write_bytes(b"pending")
    with pytest.raises(FileExistsError):
        benchmark_runner.save(output, {})
    assert pending.read_bytes() == b"pending"
    assert not output.exists()


def test_output_file_link_cannot_create_target(tmp_path, monkeypatch):
    destination = tmp_path / "not-created.json"
    link = tmp_path / "link.json"
    _link(link, destination)
    with pytest.raises(ValueError, match="regular file"):
        _invoke(freeze, link, monkeypatch)
    assert not destination.exists()


def test_link_inside_git_cannot_redirect_output(tmp_path, monkeypatch):
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / ".git").mkdir()
    link = repo / "alias"
    _link(link, tmp_path, directory=True)
    with pytest.raises(ValueError, match="outside Git"):
        _invoke(report, link / "result.md", monkeypatch)
    assert not (tmp_path / "result.md").exists()


def test_inaccessible_git_marker_stops_processing(tmp_path, monkeypatch):
    original = Path.lstat

    def inaccessible(path):
        if path == tmp_path / ".git":
            raise PermissionError("private marker")
        return original(path)

    monkeypatch.setattr(Path, "lstat", inaccessible)
    with pytest.raises(ValueError, match="Cannot verify") as error:
        _invoke(agreement, tmp_path / "private.json", monkeypatch)
    assert "private marker" not in str(error.value)


def test_relative_output_uses_working_directory(tmp_path, monkeypatch):
    (tmp_path / ".git").mkdir()
    monkeypatch.chdir(tmp_path)
    with pytest.raises(ValueError, match="outside Git"):
        _invoke(adjudication, Path("private.json"), monkeypatch)
    assert not (tmp_path / "private.json").exists()


def test_exclusive_create_after_validation(tmp_path, monkeypatch):
    output = tmp_path / "report.md"
    source = tmp_path / "input.json"
    source.write_bytes(b"{}")

    def concurrent_writer(_):
        output.write_bytes(b"previous")
        return "new report"

    monkeypatch.setattr(report, "render", concurrent_writer)
    monkeypatch.setattr("sys.argv", ["report", str(source), str(output)])
    with pytest.raises(FileExistsError):
        report.main()
    assert output.read_bytes() == b"previous"
