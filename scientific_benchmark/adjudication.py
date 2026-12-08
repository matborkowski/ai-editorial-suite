"""Offline bridge from benchmark checkpoints to human-adjudicated records."""

import argparse
import hashlib
import json
from pathlib import Path

from scientific_benchmark.benchmark_runner import load_cases, to_context
from scientific_benchmark.evaluation import OUTCOMES
from src.editorial_pipeline.screening.llm_models import (
    LLMAssessmentResponse,
    validate_response_against_context,
)


def prepare(state):
    """Preserve every planned run and every finding without assigning outcomes."""
    identity = state["identity"]
    if identity["checkpoint_version"] != 2:
        raise ValueError("Unsupported checkpoint version")
    repeats = identity["repeats"]
    if type(repeats) is not int or repeats < 1:
        raise ValueError("Invalid repeats")
    cases = load_cases(identity["split"])
    digest = hashlib.sha256(
        json.dumps(cases, sort_keys=True, ensure_ascii=False).encode("utf-8")
    ).hexdigest()
    if digest != identity["dataset_sha256"]:
        raise ValueError("Dataset identity mismatch")
    contexts = {case["case_id"]: to_context(case) for case in cases}
    planned = [(case_id, n) for case_id in contexts for n in range(1, repeats + 1)]
    indexed = {}
    for record in state["records"]:
        key = (record["case_id"], record["run"])
        if type(key[1]) is not int or key not in planned or key in indexed:
            raise ValueError("Unexpected or duplicate checkpoint record")
        indexed[key] = record
    rows = []
    for case_id, run in planned:
        original = indexed.get((case_id, run))
        row = {
            "case_id": case_id,
            "run": run,
            "status": "not_run",
            "schema_valid": None,
            "source_locations_valid": None,
            "fabricated_data": None,
            "adjudicated": False,
            "findings": [],
        }
        if original is not None:
            status = original["status"]
            if status == "completed":
                response = LLMAssessmentResponse.model_validate_json(
                    json.dumps(original["response"])
                )
                validate_response_against_context(response, contexts[case_id])
                row.update(
                    status="completed",
                    schema_valid=True,
                    source_locations_valid=True,
                    findings=[
                        {
                            "index": i,
                            "kind": finding.finding_kind,
                            "outcome": None,
                            "source_finding": finding.model_dump(mode="json"),
                        }
                        for i, finding in enumerate(response.findings, 1)
                    ],
                )
            elif status in ("in_flight", "unresolved"):
                row["status"] = "needs_review"
            else:
                raise ValueError("Unknown checkpoint status")
        rows.append(row)
    return rows


def finalize(state, reviewed):
    """Check human decisions against source records before producing scores."""
    draft = prepare(state)
    indexed = {}
    for row in reviewed:
        key = (row["case_id"], row["run"])
        if type(key[1]) is not int or key in indexed:
            raise ValueError("Duplicate or invalid review record")
        indexed[key] = row
    if set(indexed) != {(r["case_id"], r["run"]) for r in draft}:
        raise ValueError("Review does not cover every planned run")
    result = []
    for source in draft:
        row = indexed[source["case_id"], source["run"]]
        status = row["status"]
        if source["status"] == "completed":
            if status not in ("completed", "invalid_output"):
                raise ValueError("Invalid completed-run disposition")
        elif source["status"] == "needs_review":
            if status not in ("provider_error", "invalid_output"):
                raise ValueError("Unresolved run requires explicit disposition")
        elif status != "not_run":
            raise ValueError("Unexecuted run cannot be scored")

        if status != "not_run" and row.get("adjudicated") is not True:
            raise ValueError("Human adjudication required")
        if status == "completed":
            if type(row.get("fabricated_data")) is not bool:
                raise ValueError("Explicit fabrication assessment required")
            findings = row["findings"]
            expected = source["findings"]
            if len(findings) != len(expected):
                raise ValueError("All source findings must be adjudicated")
            for actual, original in zip(findings, expected, strict=True):
                if any(
                    actual.get(key) != original[key]
                    for key in ("index", "kind", "source_finding")
                ):
                    raise ValueError("Source finding was changed")
                if actual.get("outcome") not in OUTCOMES:
                    raise ValueError("Explicit finding outcome required")
            scored = [
                {"kind": f["kind"], "outcome": f["outcome"]} for f in findings
            ]
        else:
            scored = []
        record = {
            "case_id": source["case_id"],
            "run": source["run"],
            "status": status,
            "schema_valid": source["schema_valid"],
            "source_locations_valid": source["source_locations_valid"],
            "fabricated_data": (
                row.get("fabricated_data") if status == "completed" else None
            ),
            "adjudicated": row.get("adjudicated") is True,
            "findings": scored,
        }
        result.append(record)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("checkpoint", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--reviewed", type=Path)
    args = parser.parse_args()
    state = json.loads(args.checkpoint.read_text(encoding="utf-8"))
    rows = (
        prepare(state)
        if args.reviewed is None
        else finalize(state, json.loads(args.reviewed.read_text(encoding="utf-8")))
    )
    # Exclusive creation protects the checkpoint and existing human decisions.
    with args.output.open("x", encoding="utf-8") as stream:
        json.dump(rows, stream, indent=2, ensure_ascii=False, allow_nan=False)
        stream.write("\n")


if __name__ == "__main__":
    main()
