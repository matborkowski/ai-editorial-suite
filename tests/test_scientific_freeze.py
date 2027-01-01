import json
import subprocess
import sys

import pytest

from scientific_benchmark import freeze


@pytest.fixture
def repo(tmp_path, monkeypatch):
    root = tmp_path / "repo"
    folder = root / "scientific_benchmark"
    folder.mkdir(parents=True)
    (root / "docs").mkdir()
    (root / "docs/SCIENTIFIC_BENCHMARK_VALIDATION_PROTOCOL.md").write_bytes(
        b"# Protocol v1.0\n"
    )
    (folder / "evaluation.py").write_bytes(b"# scorer")
    refs = []
    for split, name in zip(freeze.SPLITS, freeze.FILES[:2], strict=True):
        (folder / name).write_text(json.dumps([{"case_id": split}]))
        refs.append(dict(case_id=split, split=split, expected_class="no_issue"))
    (folder / "ground_truth.json").write_text(json.dumps(refs))
    monkeypatch.setattr(freeze, "ROOT", root)
    monkeypatch.setattr(
        subprocess,
        "check_output",
        lambda cmd, **kw: "" if "status" in cmd else "a" * 40,
    )
    return root, tmp_path / "frozen.json"


def test_round_trip(repo, monkeypatch, capsys):
    root, path = repo

    def run(*args):
        monkeypatch.setattr(sys, "argv", ["freeze", *args])
        freeze.main()

    with pytest.raises(SystemExit):
        run("create", str(path), "--version", "1")
    with pytest.raises(ValueError):
        run("create", str(root / "bad"), "--version", "1", "--review-reconciled")
    run("create", str(path), "--version", "1", "--review-reconciled")
    pin = capsys.readouterr().out.strip()
    data = json.loads(path.read_bytes())
    assert data["splits"]["development"]["classes"]["no_issue"] == 1
    assert data["splits"]["test"]["ids"] == ["test"]
    assert len(data["sha256"]) == 5
    run("verify", str(path), "--sha256", pin)
    with pytest.raises(FileExistsError):
        freeze.create(root, path, "2")
    path.write_bytes(path.read_bytes() + b" ")
    with pytest.raises(ValueError, match="Manifest SHA"):
        freeze.verify(root, path, pin)


@pytest.mark.parametrize("filename", [*freeze.FILES, "evaluation.py"])
def test_byte_change(repo, filename):
    root, path = repo
    pin = freeze.create(root, path, "1")
    file = root / "scientific_benchmark" / filename
    file.write_bytes(file.read_bytes() + b"\r\n")
    with pytest.raises(ValueError, match="sha256"):
        freeze.verify(root, path, pin)


@pytest.mark.parametrize("ids", [[], ["development"], ["test", "test"], ["other"]])
def test_bad_membership(repo, ids):
    root, path = repo
    (root / "scientific_benchmark/test_cases.json").write_text(
        json.dumps([dict(case_id=k) for k in ids])
    )
    with pytest.raises(ValueError):
        freeze.create(root, path, "1")
    assert not path.exists()


def test_checkout(repo, monkeypatch):
    root, path = repo
    pin = freeze.create(root, path, "1")
    monkeypatch.setattr(subprocess, "check_output", lambda cmd, **kw: "dirty")
    with pytest.raises(ValueError, match="clean"):
        freeze.verify(root, path, pin)
    monkeypatch.setattr(freeze, "revision", lambda root: "b" * 40)
    with pytest.raises(ValueError, match="revision"):
        freeze.verify(root, path, pin)


def test_m10_retained_dataset_and_templates():
    splits = freeze.snapshot(freeze.ROOT)["splits"]
    for name, counts in [("development", (10, 4, 5)), ("test", (20, 10, 10))]:
        split = splits[name]
        assert split["classes"] == dict(zip(freeze.CLASSES, counts, strict=True))
        assert "M017" not in split["ids"]
        template = (
            freeze.ROOT / "scientific_benchmark" / f"{name}_records_template.json"
        )
        records = json.loads(template.read_bytes())
        assert sorted((row["case_id"], row["run"]) for row in records) == [
            (key, run) for key in split["ids"] for run in range(1, 4)
        ]
        assert all(
            row["status"] == "not_run" and not row["findings"] for row in records
        )
