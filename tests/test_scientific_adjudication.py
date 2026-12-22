import hashlib
import json

import pytest

from scientific_benchmark.adjudication import finalize, main, prepare
from scientific_benchmark.benchmark_runner import ROOT, load_cases
from scientific_benchmark.evaluation import evaluate


@pytest.fixture
def state():
    cases = load_cases("development")
    return {
        "identity": {
            "checkpoint_version": 2,
            "split": "development",
            "repeats": 1,
            "dataset_sha256": hashlib.sha256(
                json.dumps(cases, sort_keys=True, ensure_ascii=False).encode("utf-8")
            ).hexdigest(),
        },
        "records": [
            {
                "case_id": cases[0]["case_id"],
                "run": 1,
                "status": "completed",
                "response": {
                    "status": "issues_detected",
                    "assessed_block_ids": ["b001"],
                    "findings": [
                        {
                            "severity": "major",
                            "finding_kind": "observed_issue",
                            "title": "Replication",
                            "description": "Technical replicates.",
                            "recommended_action": "Clarify independent units.",
                            "source_references": [
                                {
                                    "block_id": "b001",
                                    "start_offset": 0,
                                    "end_offset": 10,
                                    "rationale": "Relevant passage.",
                                }
                            ],
                        }
                    ],
                },
            }
        ],
    }


def reviewed_rows(state):
    rows = prepare(state)
    rows[0]["adjudicated"] = True
    rows[0]["fabricated_data"] = False
    rows[0]["findings"][0]["outcome"] = "correct_detection"
    return rows


def test_prepare_preserves_findings_and_planned_runs(state):
    rows = prepare(state)
    assert len(rows) == len(load_cases("development")) * state["identity"]["repeats"]
    assert rows[0]["findings"][0]["outcome"] is None
    assert rows[0]["adjudicated"] is False
    assert rows[0]["fabricated_data"] is None
    assert all(r["status"] == "not_run" for r in rows[1:])


@pytest.mark.parametrize("change", ["replace", "delete"])
def test_original_assessment_is_immutable(state, change):
    rows = reviewed_rows(state)
    if change == "replace":
        rows[0]["assessment_status"] = "insufficient_information"
    else:
        rows[0].pop("assessment_status", None)
    with pytest.raises(ValueError):
        finalize(state, rows)


def test_finalize_compatible_with_evaluator(state):
    records = finalize(state, reviewed_rows(state))
    truth = json.loads((ROOT / "ground_truth.json").read_text(encoding="utf-8"))
    report = evaluate(truth, records, split="development", repeats=1)
    assert report["counts"]["correct_detection"] == 1
    assert report["counts"]["not_run"] == len(load_cases("development")) - 1


@pytest.mark.parametrize("change", ["outcome", "kind", "index", "source", "drop"])
def test_missing_or_changed_finding_rejected(state, change):
    rows = reviewed_rows(state)
    finding = rows[0]["findings"][0]
    if change == "drop":
        rows[0]["findings"] = []
    elif change == "source":
        finding["source_finding"]["title"] = "Changed"
    else:
        finding[change] = None
    with pytest.raises(ValueError):
        finalize(state, rows)


@pytest.mark.parametrize("field", ["adjudicated", "fabricated_data"])
def test_human_decisions_required(state, field):
    rows = reviewed_rows(state)
    rows[0][field] = None
    with pytest.raises(ValueError):
        finalize(state, rows)


@pytest.mark.parametrize("status", ["in_flight", "unresolved"])
def test_unresolved_requires_explicit_disposition(state, status):
    state["records"][0]["status"] = status
    rows = prepare(state)
    assert rows[0]["status"] == "needs_review"
    with pytest.raises(ValueError):
        finalize(state, rows)
    rows[0].update(status="provider_error", adjudicated=True)
    records = finalize(state, rows)
    assert records[0]["schema_valid"] is None
    assert records[0]["status"] == "provider_error"


def test_invalid_output_disposition(state):
    rows = prepare(state)
    rows[0].update(status="invalid_output", adjudicated=True)
    result = finalize(state, rows)[0]
    assert result["findings"] == []
    assert result["assessment_status"] == "issues_detected"


@pytest.mark.parametrize(
    "change", ["duplicate", "unknown", "dataset", "version", "repeats"]
)
def test_invalid_checkpoint_rejected(state, change):
    if change == "duplicate":
        state["records"].append(state["records"][0])
    elif change == "unknown":
        state["records"][0]["case_id"] = "UNKNOWN"
    elif change == "dataset":
        state["identity"]["dataset_sha256"] = "wrong"
    elif change == "version":
        state["identity"]["checkpoint_version"] = 1
    else:
        state["identity"]["repeats"] = 0
    with pytest.raises(ValueError):
        prepare(state)


@pytest.mark.parametrize("version", [None, True, 2.0, 3.0, "3", 4])
def test_unsupported_version_rejected(state, version):
    state["identity"]["checkpoint_version"] = version
    with pytest.raises(ValueError, match="Unsupported checkpoint version"):
        prepare(state)


@pytest.mark.parametrize(
    ("section", "key"),
    [
        ("root", "identity"),
        ("root", "records"),
        ("identity", "checkpoint_version"),
        ("identity", "split"),
        ("identity", "repeats"),
        ("identity", "dataset_sha256"),
        ("record", "case_id"),
        ("record", "run"),
        ("record", "status"),
        ("record", "response"),
    ],
)
def test_missing_checkpoint_field_rejected(state, section, key):
    sections = {
        "root": state,
        "identity": state["identity"],
        "record": state["records"][0],
    }
    del sections[section][key]
    with pytest.raises(ValueError):
        prepare(state)


@pytest.mark.parametrize("records", [None, {}, [None], [{"case_id": []}]])
def test_malformed_records_rejected(state, records):
    state["records"] = records
    with pytest.raises(ValueError):
        prepare(state)


def test_invalid_source_pointer_rejected(state):
    state["records"][0]["response"]["findings"][0]["source_references"][0][
        "end_offset"
    ] = 100000
    with pytest.raises(ValueError):
        prepare(state)


@pytest.mark.parametrize("change", ["missing", "duplicate", "not_run", "completed"])
def test_invalid_review_records_rejected(state, change):
    rows = reviewed_rows(state)
    if change == "missing":
        rows.pop()
    elif change == "duplicate":
        rows.append(rows[0])
    elif change == "not_run":
        rows[1]["status"] = "completed"
    else:
        rows[0]["status"] = "not_run"
    with pytest.raises(ValueError):
        finalize(state, rows)


def test_cli_exclusive_output_and_finalize(state, tmp_path, monkeypatch):
    checkpoint = tmp_path / "checkpoint.json"
    draft = tmp_path / "draft.json"
    output = tmp_path / "final.json"
    checkpoint.write_text(json.dumps(state), encoding="utf-8")
    monkeypatch.setattr("sys.argv", ["adjudication", str(checkpoint), str(draft)])
    main()
    with pytest.raises(FileExistsError):
        main()
    draft.write_text(json.dumps(reviewed_rows(state)), encoding="utf-8")
    monkeypatch.setattr(
        "sys.argv",
        ["adjudication", str(checkpoint), str(output), "--reviewed", str(draft)],
    )
    main()
    assert json.loads(output.read_text(encoding="utf-8"))[0]["adjudicated"]


@pytest.mark.parametrize("level", ["partial", None, "none"])
def test_review_cannot_change_coverage(state, level):
    rows = reviewed_rows(state)
    assert rows[0]["source_coverage"] == "full"
    rows[0]["source_coverage"] = level
    with pytest.raises(ValueError, match="coverage"):
        finalize(state, rows)


def test_empty_coverage_survives_review(state):
    state["records"][0]["response"] = {
        "status": "no_issues_detected",
        "assessed_block_ids": [],
        "findings": [],
    }
    rows = prepare(state)
    rows[0].update(adjudicated=True, fabricated_data=False)
    assert finalize(state, rows)[0]["source_coverage"] == "none"


def test_rejected_response_retains_fabrication_decision(state):
    rows = reviewed_rows(state)
    rows[0].update(status="invalid_output", fabricated_data=True)
    records = finalize(state, rows)
    assert records[0]["fabricated_data"] is True
    assert records[0]["findings"] == []
