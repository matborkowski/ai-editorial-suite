"""Offline bridge from benchmark checkpoints to human-adjudicated records."""

import argparse
import hashlib
import json
import re
from decimal import Decimal, InvalidOperation
from pathlib import Path

from pydantic import ValidationError

from scientific_benchmark.benchmark_runner import (
    load_cases,
    plan_pin,
    to_context,
    verify_guard,
)
from scientific_benchmark.evaluation import OUTCOMES
from scientific_benchmark.private_paths import new_output
from src.editorial_pipeline.screening.budget_controller import BudgetConfig, TokenPrice
from src.editorial_pipeline.screening.llm_models import (
    LLMAssessmentResponse,
    validate_response_against_context,
)
from src.editorial_pipeline.screening.llm_provider_openai import TokenUsage
from src.editorial_pipeline.screening_models import APIExecutionMetadata

_CACHE_PRICES = {"cached_input_usd_per_million", "cache_write_usd_per_million"}
_DETAILED_USAGE = {"cached_tokens", "cache_write_tokens", "reasoning_tokens"}


def _decimal(value: str) -> Decimal:
    if not isinstance(value, str):
        raise ValueError("Invalid checkpoint decimal")
    return Decimal(value)


def _validate_settings(identity: dict, version: int) -> None:
    settings = identity.get("experiment_settings")
    if not isinstance(settings, dict):
        raise ValueError("Missing experiment settings")
    provider = settings.get("provider")
    budget = settings.get("budget")
    if not isinstance(provider, dict) or not isinstance(budget, dict):
        raise ValueError("Invalid experiment settings")
    if version == 2 and _CACHE_PRICES.intersection(budget):
        raise ValueError("Incompatible v2 checkpoint settings")
    if version == 3 and not _CACHE_PRICES.issubset(budget):
        raise ValueError("Missing cache prices")
    try:
        BudgetConfig(
            limit_pln=_decimal(budget["limit_pln"]),
            usd_to_pln=_decimal(budget["usd_to_pln"]),
            reserve_output_tokens=budget["reserve_output_tokens"],
            price=TokenPrice(
                input_usd_per_million=_decimal(budget["input_usd_per_million"]),
                output_usd_per_million=_decimal(budget["output_usd_per_million"]),
                **{
                    key: _decimal(budget[key])
                    for key in _CACHE_PRICES
                    if budget.get(key) is not None
                },
            ),
        )
    except (KeyError, InvalidOperation, ValueError):
        raise ValueError("Invalid checkpoint budget") from None

    bound = settings.get("input_token_bound")
    cap = provider.get("max_output_tokens")
    if (
        type(bound) is not int
        or bound < 1
        or type(cap) is not int
        or cap < 1
        or provider.get("provider_id") != "openai"
        or provider.get("service_tier") != "default"
        or provider.get("store") is not False
        or "reasoning_effort" not in provider
        or provider["reasoning_effort"] not in (None, "low", "medium", "high")
        or (
            "prompt_cache_options" in provider
            and provider["prompt_cache_options"] != {"mode": "implicit", "ttl": "30m"}
        )
        or not all(
            isinstance(identity.get(key), str) and identity[key].strip()
            for key in ("model_id", "prompt_version", "response_schema_version")
        )
        or not re.fullmatch(r"[a-zA-Z0-9_.-]{1,128}", identity["model_id"])
        or provider.get("model_id") != identity["model_id"]
        or not all(
            isinstance(digest, str) and re.fullmatch("[0-9a-f]{64}", digest)
            for digest in (
                identity.get("journal_config_sha256"),
                budget.get("ledger_path_sha256"),
            )
        )
    ):
        raise ValueError("Invalid checkpoint provenance")


def _resolved_model(record: dict, identity: dict) -> str | None:
    try:
        metadata = record["execution"]
        execution = APIExecutionMetadata.model_validate(metadata)
    except (KeyError, ValidationError):
        raise ValueError("Invalid checkpoint execution metadata") from None
    provider = identity["experiment_settings"]["provider"]
    if (
        "resolved_model_id" not in metadata
        or execution.requested_model_id != identity["model_id"]
        or execution.prompt_version != identity["prompt_version"]
        or execution.response_schema_version != identity["response_schema_version"]
        or execution.reasoning_effort != provider["reasoning_effort"]
        or execution.max_output_tokens != provider["max_output_tokens"]
        or metadata.get("requested_service_tier") != provider["service_tier"]
        or metadata.get("store") is not provider["store"]
    ):
        raise ValueError("Inconsistent checkpoint execution metadata")
    return execution.resolved_model_id


def _validate_v3_completion(record: dict) -> None:
    try:
        TokenUsage(
            input_tokens=record["input_tokens"],
            output_tokens=record["output_tokens"],
            cached_tokens=record["cached_tokens"],
            cache_write_tokens=record["cache_write_tokens"],
            reasoning_tokens=record["reasoning_tokens"],
        )
        cost = _decimal(record["estimated_cost_pln"])
    except (KeyError, ValueError, TypeError, InvalidOperation):
        raise ValueError("Invalid checkpoint usage or cost") from None
    if (
        not cost.is_finite()
        or cost < 0
        or record.get("schema_valid") is not True
        or record.get("source_locations_valid") is not True
        or record.get("adjudicated") is not False
        or record.get("fabricated_data", False) is not None
    ):
        raise ValueError("Inconsistent checkpoint metadata")


def _bound(identity: dict) -> bool:
    return "ledger_id" in identity.get("experiment_settings", {}).get("budget", {})


def read_checkpoint(path: Path, *, approved_pin: str | None = None) -> dict:
    """Read and verify the very same bytes. Legacy input is for offline review only."""
    raw = path.read_bytes()
    state = json.loads(raw)
    identity = state["identity"]
    pin = plan_pin(identity)
    if approved_pin is not None and (approved_pin != pin or not _bound(identity)):
        raise ValueError("Unapproved or historical checkpoint")
    if _bound(identity) or path.with_suffix(path.suffix + ".guard").exists():
        verify_guard(path, raw, pin)
    return state


def prepare(state):
    """Preserve every planned run and every finding without assigning outcomes."""
    if not isinstance(state, dict) or not isinstance(state.get("identity"), dict):
        raise ValueError("Invalid checkpoint identity")
    identity = state["identity"]
    version = identity.get("checkpoint_version")
    if type(version) is not int or version not in (2, 3):
        raise ValueError("Unsupported checkpoint version")
    # Minimal legacy v2 review records have neither settings nor execution metadata.
    has_settings = version == 3 or "experiment_settings" in identity
    if has_settings:
        _validate_settings(identity, version)
    if not isinstance(state.get("records"), list) or not isinstance(
        identity.get("split"), str
    ):
        raise ValueError("Invalid checkpoint structure")
    repeats = identity.get("repeats")
    if type(repeats) is not int or repeats < 1:
        raise ValueError("Invalid repeats")
    cases = load_cases(identity["split"])
    digest = hashlib.sha256(
        json.dumps(cases, sort_keys=True, ensure_ascii=False).encode("utf-8")
    ).hexdigest()
    if digest != identity.get("dataset_sha256"):
        raise ValueError("Dataset identity mismatch")
    contexts = {case["case_id"]: to_context(case) for case in cases}
    planned = [(case_id, n) for case_id in contexts for n in range(1, repeats + 1)]
    indexed = {}
    for record in state["records"]:
        if not isinstance(record, dict) or not isinstance(record.get("case_id"), str):
            raise ValueError("Invalid checkpoint record")
        if version == 2 and _DETAILED_USAGE.intersection(record):
            raise ValueError("Incompatible v2 checkpoint usage")
        key = (record["case_id"], record.get("run"))
        if type(key[1]) is not int or key not in planned or key in indexed:
            raise ValueError("Unexpected or duplicate checkpoint record")
        indexed[key] = record
    provenance = {
        "plan_pin": plan_pin(identity),
        "checkpoint_state_sha256": plan_pin(state),
        "manifest_sha256": identity.get("manifest_sha256"),
        "bound": _bound(identity),
    }
    models = set()
    rows = []
    for case_id, run in planned:
        original = indexed.get((case_id, run))
        row = {
            "provenance": provenance.copy(),
            "case_id": case_id,
            "run": run,
            "status": "not_run",
            "assessment_status": None,
            "source_coverage": None,
            "schema_valid": None,
            "source_locations_valid": None,
            "fabricated_data": None,
            "adjudicated": False,
            "findings": [],
        }
        if original is not None:
            status = original.get("status")
            if status == "completed":
                if version == 3:
                    _validate_v3_completion(original)
                if has_settings:
                    models.add(_resolved_model(original, identity))
                    if len(models) > 1:
                        raise ValueError("Provider-reported model changed")
                elif "execution" in original:
                    raise ValueError("Missing experiment settings")
                try:
                    response = LLMAssessmentResponse.model_validate_json(
                        json.dumps(original.get("response"))
                    )
                except ValidationError:
                    raise ValueError("Invalid checkpoint response") from None
                validate_response_against_context(response, contexts[case_id])
                assessed = set(response.assessed_block_ids)
                supplied = set(contexts[case_id].block_ids)
                coverage = "none"
                if assessed:
                    coverage = "full" if assessed == supplied else "partial"
                row.update(
                    source_coverage=coverage,
                    status="completed",
                    assessment_status=response.status.value,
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
                if original.get("phase") != "not_sent":
                    row.update(
                        status="needs_review",
                        schema_valid=original.get("schema_valid"),
                        source_locations_valid=original.get("source_locations_valid"),
                    )
                    if original.get("failure") in (
                        "invalid_schema",
                        "invalid_source",
                        "output_guard",
                    ):
                        row.update(
                            status="invalid_output",
                            assessment_status=original.get("assessment_status"),
                        )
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
        if row.get("provenance") != source["provenance"]:
            raise ValueError("Review does not match checkpoint provenance")
        for field in ("schema_valid", "source_locations_valid"):
            if field not in row or row[field] is not source[field]:
                raise ValueError("Technical evidence changed")
        if (
            "assessment_status" not in row
            or row["assessment_status"] != source["assessment_status"]
        ):
            raise ValueError("Original assessment status missing or changed")
        if row.get("source_coverage") != source["source_coverage"]:
            raise ValueError("Source coverage missing or changed")
        status = row["status"]
        if source["status"] == "completed":
            if status not in ("completed", "invalid_output"):
                raise ValueError("Invalid completed-run disposition")
        elif source["status"] == "invalid_output":
            if status != "invalid_output":
                raise ValueError("Rejected response requires invalid_output")
        elif source["status"] == "needs_review":
            if status not in ("provider_error", "invalid_output"):
                raise ValueError("Unresolved run requires explicit disposition")
        elif status != "not_run":
            raise ValueError("Unexecuted run cannot be scored")

        fabricated = row.get("fabricated_data")
        if fabricated is not None and (
            type(fabricated) is not bool
            or status not in ("completed", "invalid_output")
        ):
            raise ValueError("Invalid fabrication assessment")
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
            scored = [{"kind": f["kind"], "outcome": f["outcome"]} for f in findings]
        else:
            scored = []
        record = {
            "provenance": source["provenance"],
            "case_id": source["case_id"],
            "run": source["run"],
            "status": status,
            "assessment_status": source["assessment_status"],
            "source_coverage": source["source_coverage"],
            "schema_valid": source["schema_valid"],
            "source_locations_valid": source["source_locations_valid"],
            "fabricated_data": fabricated,
            "adjudicated": row.get("adjudicated") is True,
            "findings": scored,
        }
        result.append(record)
    return result


def verify_final(state: dict, records: list[dict]) -> None:
    """Replay the compact human decisions against the original guarded source."""
    draft = prepare(state)
    for row, decision in zip(draft, records, strict=True):
        for key in ("status", "adjudicated", "fabricated_data"):
            row[key] = decision.get(key)
        if row["status"] == "completed":
            for finding, scored in zip(
                row["findings"], decision["findings"], strict=True
            ):
                finding["outcome"] = scored.get("outcome")
    if plan_pin(finalize(state, draft)) != plan_pin(records):
        raise ValueError("Final records do not match guarded checkpoint")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("checkpoint", type=Path)
    parser.add_argument("output", type=Path, nargs="?")
    parser.add_argument("--diagnose", action="store_true")
    parser.add_argument("--reviewed", type=Path)
    args = parser.parse_args()
    if args.diagnose:
        if args.output or args.reviewed:
            parser.error("Diagnosis cannot create or finalize review records")
        records = json.loads(args.checkpoint.read_bytes())["records"]
        print(
            json.dumps(
                {
                    "unverified": True,
                    "records": len(records),
                    "unresolved": sum(r.get("status") != "completed" for r in records),
                }
            )
        )
        return
    if not args.output:
        parser.error("Review output required")
    output = new_output(args.output)
    state = read_checkpoint(args.checkpoint)
    rows = (
        prepare(state)
        if args.reviewed is None
        else finalize(state, json.loads(args.reviewed.read_text(encoding="utf-8")))
    )
    # Exclusive creation protects the checkpoint and existing human decisions.
    with output.open("x", encoding="utf-8") as stream:
        json.dump(rows, stream, indent=2, ensure_ascii=False, allow_nan=False)
        stream.write("\n")


if __name__ == "__main__":
    main()
