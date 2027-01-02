"""Run one explicitly approved synthetic benchmark batch on a trusted local machine."""

import hmac
import json
import os
import sys

from scientific_benchmark import benchmark_runner, operator_preview
from src.editorial_pipeline.privacy_models import (
    DataClassification,
    ProcessingMode,
    ProcessingRequest,
)
from src.editorial_pipeline.screening.external_methodology import (
    ExternalMethodologyService,
)
from src.editorial_pipeline.screening.provider_registry import (
    ProviderApproval,
    ProviderRegistry,
)


class InvalidLocalCredential(ValueError):
    """Malformed local input before opening any provider or reserving funds."""


class ModelAccessFailure(Exception):
    pass


def _execute(args):
    if any(name in os.environ for name in ("CI", "GITHUB_ACTIONS", "OPENAI_LOG")):
        raise ValueError("Live benchmark prohibited in this environment")
    key = os.environ.get("OPENAI_API_KEY", "")
    if (
        len(key) < 20
        or not key.isascii()
        or not key.isprintable()
        or any(c.isspace() for c in key)
    ):
        raise InvalidLocalCredential
    args.output = operator_preview._private_path(args.output, optional=True)
    args.checkpoint = operator_preview._private_path(args.checkpoint, optional=True)
    report, budget, plan_options = operator_preview._prepare(args)
    if (
        not hmac.compare_digest(report["pin"], args.approved_pin)
        or not report["budget_ready"]
        or report["completed_calls"] != args.expected_completed
        or args.max_calls > report["pending_calls"]
    ):
        raise ValueError("Batch approval or preflight mismatch")
    with operator_preview._provider() as provider:
        try:
            provider.check_model_access()
        except Exception:
            raise ModelAccessFailure from None
        # Persist a non-reserving receipt before generation. A receipt is not
        # evidence of authorization, dispatch or successful billing reconciliation.
        operator_preview._write_report(
            args,
            {
                **report,
                "model_list_verified": True,
                "approved_start_completed_calls": args.expected_completed,
                "approved_batch_max_calls": args.max_calls,
            },
        )
        registry = ProviderRegistry(
            approvals=(
                ProviderApproval(
                    provider_id="openai",
                    model_id=provider.model_id,
                    allowed_classifications=(DataClassification.SYNTHETIC,),
                ),
            )
        )
        service = ExternalMethodologyService(
            provider=provider,
            registry=registry,
            budget=budget,
            input_token_bound=operator_preview.INPUT_TOKEN_BOUND,
        )
        operator_preview._check_checkpoint(args.checkpoint)
        state = benchmark_runner.run(
            service,
            **plan_options,
            request=ProcessingRequest(
                classification=DataClassification.SYNTHETIC,
                mode=ProcessingMode.API,
                processing_authorized=True,
                provider_approved=True,
            ),
            max_calls=args.max_calls,
            approved_pin=args.approved_pin,
            expected_completed_calls=args.expected_completed,
        )
    reviewed = report.get("reviewed_invalid_calls", 0)
    return {
        **(
            {
                "reviewed_invalid_calls": reviewed,
                "attempted_calls": len(state["records"]),
            }
            if reviewed
            else {}
        ),
        "run_status": state["run_status"],
        "stop_reason": state["stop_reason"],
        "completed_calls": sum(r["status"] == "completed" for r in state["records"]),
        "unresolved_calls": sum(r["status"] != "completed" for r in state["records"])
        - reviewed,
    }


def main(argv: list[str] | None = None) -> int:
    args = operator_preview._arguments(argv, live=True)
    try:
        summary = _execute(args)
    except ModelAccessFailure:
        print(
            "Model list check failed. No generation or reservation attempted.",
            file=sys.stderr,
        )
        return 2
    except InvalidLocalCredential:
        print("Invalid local API key format. No dispatch attempted.", file=sys.stderr)
        return 2
    except Exception:
        # Do not log exceptions or infer that nothing was dispatched.
        print(
            "Benchmark stopped. Preserve the receipt, checkpoint and ledger; "
            "inspect private state before any new approval.",
            file=sys.stderr,
        )
        return 1
    print(json.dumps(summary))
    return 0 if summary["run_status"] in {"paused", "completed"} else 3


if __name__ == "__main__":
    raise SystemExit(main())
