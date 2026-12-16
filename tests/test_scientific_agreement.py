import json
import sys

import pytest

from scientific_benchmark.agreement import CLASSES, compare, main, read_plan


def sample():
    ids = ["A", "B", "C", "D"]

    def rows(labels, day):
        return [
            dict(
                case_id=k,
                label=CLASSES[i],
                date=day,
                reviewer="owner",
                source_version="v1",
                criteria_version="1",
            )
            for k, i in zip(ids, labels, strict=True)
        ]

    return dict(
        split="test",
        selected=ids,
        r1=rows([0, 0, 1, 2], "2026-12-16"),
        r2=rows([0, 1, 1, 2], "2026-12-23")[::-1],
    )


def test_agreement():
    d = sample()
    r = compare(d, set("ABCD"), set("ABCD"))
    assert r["class_discrepancies"] == ["B"]
    assert r["observed_agreement"] == 0.75
    assert r["expected_agreement"] == 5 / 16
    assert r["cohen_kappa"] == pytest.approx(7 / 11)
    assert r["r1_by_r2"][CLASSES[0]][CLASSES[1]] == 1
    d["selected"] = ["C", "D"]
    d["r2"] = d["r2"][:2]
    assert compare(d, set("ABCD"), set("CD"))["cohen_kappa"] == 1
    d["r2"][0]["label"], d["r2"][1]["label"] = CLASSES[1], CLASSES[2]
    assert compare(d, set("ABCD"), set("CD"))["cohen_kappa"] == -1


@pytest.mark.parametrize(
    "field,value",
    [
        ("label", "unknown"),
        ("date", "2026-12-22"),
        ("date", "bad"),
        ("reviewer", "other"),
        ("criteria_version", "2"),
        ("source_version", "2"),
        ("case_id", "C"),
    ],
)
def test_invalid_pair(field, value):
    d = sample()
    d["r2"][0][field] = value
    with pytest.raises(ValueError):
        compare(d, set("ABCD"), set("ABCD"))


@pytest.mark.parametrize("key", ["r1", "r2", "selected"])
def test_missing_or_unplanned(key):
    d = sample()
    d[key].pop()
    with pytest.raises(ValueError):
        compare(d, set("ABCD"), set("ABCD"))


def test_cli(tmp_path, monkeypatch):
    d = sample()
    d.update(
        split="development",
        selected=["M001"],
        r1=[dict(d["r1"][0], case_id="M001")],
        r2=[dict(d["r2"][-1], case_id="M001")],
    )
    src, out = tmp_path / "input.json", tmp_path / "output.json"
    src.write_text(json.dumps(d), encoding="utf-8")
    plan = tmp_path / "plan.md"
    plan.write_bytes(b"## M001 Methods")
    monkeypatch.setattr(
        sys, "argv", ["agreement", str(src), str(out), "--plan", str(plan)]
    )
    main()
    assert json.loads(out.read_text())["cohen_kappa"] is None
    with pytest.raises(FileExistsError):
        main()
    with pytest.raises(ValueError):
        compare(d, {"Z"}, {"M001"})


@pytest.mark.parametrize("heading", [b"", b"## M001\n## M001", b"## invalid"])
def test_invalid_plan(heading):
    with pytest.raises(ValueError):
        read_plan(heading)


def test_matching_omissions_still_fail():
    d = sample()
    d["selected"].pop()
    d["r2"].pop(0)
    with pytest.raises(ValueError, match="R2 plan"):
        compare(d, set("ABCD"), set("ABCD"))
