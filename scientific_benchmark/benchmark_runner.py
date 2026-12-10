"""Checkpointed benchmark execution through AES; no live CLI or implicit credentials."""

import argparse
import hashlib
import json
import os
from pathlib import Path

from src.editorial_pipeline.privacy_models import ProcessingRequest
from src.editorial_pipeline.screening.context_builder import AssessmentContext
from src.editorial_pipeline.screening.external_methodology import (
    ExternalMethodologyService,
)
from src.editorial_pipeline.screening.llm_request import (
    PROMPT_VERSION,
    RESPONSE_SCHEMA_VERSION,
    build_methodology_request,
)
from src.editorial_pipeline.screening_models import BlockType, JournalConfig, TextBlock

ROOT = Path(__file__).parent


def load_cases(split):
    if split not in {"development", "test"}:
        raise ValueError("Invalid split")
    cases = json.loads((ROOT / f"{split}_cases.json").read_text(encoding="utf-8"))
    if not cases or len({c["case_id"] for c in cases}) != len(cases):
        raise ValueError("Empty or duplicate cases")
    for case in cases:
        build_methodology_request(to_context(case))
    return cases


def to_context(case):
    if set(case) != {"case_id", "blocks"}:
        raise ValueError("Unexpected fixture fields")
    blocks = []
    for block in case["blocks"]:
        if set(block) != {"block_id", "section", "text"}:
            raise ValueError("Unexpected source fields")
        blocks.append(
            TextBlock(
                block_id=block["block_id"],
                section=block["section"].lower(),
                text=block["text"],
                block_type=BlockType.PARAGRAPH,
            )
        )
    return AssessmentContext(
        assessment="methodology",
        manuscript_id=case["case_id"],
        blocks=tuple(blocks),
    )


def save(path, state):
    tmp = path.with_suffix(path.suffix + ".tmp")
    with tmp.open("w", encoding="utf-8") as stream:
        json.dump(state, stream, ensure_ascii=False, indent=2, allow_nan=False)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(tmp, path)


def run(service, *, request, config, split, checkpoint, max_calls, repeats=3):
    """Explicitly supplied service only; single writer; stop on any failed call.

    No ground truth is loaded here. All costs originate in AES BudgetController.
    Caller must use trusted deployment configuration and a shared persistent ledger.
    """
    if type(service) is not ExternalMethodologyService:
        raise TypeError("Expected trusted ExternalMethodologyService")
    if type(max_calls) is not int or max_calls < 1:
        raise ValueError("Explicit positive max_calls required")
    if type(repeats) is not int or repeats < 1:
        raise ValueError("Invalid repeats")
    request = ProcessingRequest.model_validate(request)
    config = JournalConfig.model_validate(config)
    if (
        request.classification.value != "synthetic"
        or request.mode.value != "api"
        or not request.processing_authorized
        or not request.provider_approved
        or not config.external_ai_allowed
    ):
        raise ValueError("Explicit synthetic API authorization required")
    cases = load_cases(split)
    identity = {
        "checkpoint_version": 3,
        "experiment_settings": service.experiment_settings(),
        "split": split,
        "repeats": repeats,
        "model_id": service.model_id,
        "prompt_version": PROMPT_VERSION,
        "response_schema_version": RESPONSE_SCHEMA_VERSION,
        "journal_config_sha256": hashlib.sha256(
            config.model_dump_json().encode("utf-8")
        ).hexdigest(),
        "dataset_sha256": hashlib.sha256(
            json.dumps(
                cases,
                sort_keys=True,
                ensure_ascii=False,
            ).encode("utf-8")
        ).hexdigest(),
    }
    checkpoint = Path(checkpoint)
    checkpoint.parent.mkdir(parents=True, exist_ok=True)
    lock = checkpoint.with_suffix(checkpoint.suffix + ".lock")
    fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    os.close(fd)
    try:
        state = (
            json.loads(checkpoint.read_text(encoding="utf-8"))
            if checkpoint.exists()
            else {
                "identity": identity,
                "records": [],
            }
        )
        if state["identity"] != identity:
            raise ValueError("Checkpoint identity mismatch")
        if any(r["status"] != "completed" for r in state["records"]):
            raise ValueError("Unresolved run; reconcile ledger before continuing")
        models = {r["execution"]["resolved_model_id"] for r in state["records"]}
        if len(models) > 1:
            raise ValueError("Provider-reported model changed; review experiment")
        done = {(r["case_id"], r["run"]) for r in state["records"]}
        planned = {(c["case_id"], n) for c in cases for n in range(1, repeats + 1)}
        if len(done) != len(state["records"]) or not done <= planned:
            raise ValueError("Invalid checkpoint records")
        calls = 0
        for case in cases:
            for repetition in range(1, repeats + 1):
                if (case["case_id"], repetition) in done:
                    continue
                if calls >= max_calls:
                    return state
                record = {
                    "case_id": case["case_id"],
                    "run": repetition,
                    "status": "in_flight",
                }
                state["records"].append(record)
                save(checkpoint, state)
                calls += 1
                try:
                    if service.experiment_settings() != identity["experiment_settings"]:
                        raise ValueError("Experiment settings changed")
                    result = service.assess(to_context(case), request, config)
                    record.update(
                        status="completed",
                        response=result.assessment.model_dump(mode="json"),
                        input_tokens=result.input_tokens,
                        output_tokens=result.output_tokens,
                        cached_tokens=result.cached_tokens,
                        cache_write_tokens=result.cache_write_tokens,
                        reasoning_tokens=result.reasoning_tokens,
                        estimated_cost_pln=str(result.estimated_cost_pln),
                        execution=result.execution.model_dump(mode="json"),
                        schema_valid=True,
                        source_locations_valid=True,
                        fabricated_data=None,
                        adjudicated=False,
                    )
                except Exception:
                    # Service owns the billing ledger. Never guess failed-call costs.
                    record.update(status="unresolved", estimated_cost_pln=None)
                    save(checkpoint, state)
                    return state
                save(checkpoint, state)
                # A changed provider-reported model must not silently mix runs.
                models = {
                    r["execution"]["resolved_model_id"]
                    for r in state["records"]
                    if r["status"] == "completed"
                }
                if len(models) > 1:
                    return state
        return state
    finally:
        lock.unlink()


def main():
    parser = argparse.ArgumentParser(description="Offline benchmark plan only")
    parser.add_argument(
        "--split", choices=["development", "test"], default="development"
    )
    parser.add_argument("--repeats", type=int, default=3)
    args = parser.parse_args()
    if args.repeats < 1:
        parser.error("Positive repeats required")
    print(
        json.dumps(
            {
                "split": args.split,
                "planned_calls": len(load_cases(args.split)) * args.repeats,
                "api_calls": 0,
                "mode": "dry_run",
            }
        )
    )


if __name__ == "__main__":
    main()
