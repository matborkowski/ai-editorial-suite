"""One-shot synthetic API smoke test. Default CLI mode never calls a provider."""

import argparse
import json
import os
from decimal import Decimal
from pathlib import Path

import httpx
from openai import OpenAI

from scientific_benchmark.benchmark_runner import save, to_context
from src.editorial_pipeline.privacy_models import (
    DataClassification,
    ProcessingMode,
    ProcessingRequest,
)
from src.editorial_pipeline.screening.budget_controller import (
    BudgetConfig,
    BudgetController,
    TokenPrice,
)
from src.editorial_pipeline.screening.external_methodology import (
    ExternalMethodologyService,
)
from src.editorial_pipeline.screening.llm_provider_openai import OpenAIProvider
from src.editorial_pipeline.screening.provider_registry import (
    ProviderApproval,
    ProviderRegistry,
)
from src.editorial_pipeline.screening_models import JournalConfig

REPO = Path(__file__).resolve().parents[1]
APPROVAL = "I_APPROVE_ONE_SYNTHETIC_API_CALL"
INPUT_BOUND = 20000
OUTPUT_BOUND = 4096
LIMIT = Decimal("100")


def smoke_context():
    # Fixed M001 development excerpt. No file upload or arbitrary source input.
    return to_context(
        {
            "case_id": "M001",
            "blocks": [
                {
                    "block_id": "b001",
                    "section": "Methods",
                    "text": (
                        "One homogenized leaf extract was injected into the HPLC "
                        "system three times. Each injection was treated as an "
                        "independent biological replicate (n = 3) when estimating "
                        "variation among plants."
                    ),
                }
            ],
        }
    )


def execute_once():
    if os.environ.get("CI") or os.environ.get("GITHUB_ACTIONS"):
        raise ValueError("Live calls are prohibited in CI")
    if os.environ.get("AES_SMOKE_APPROVAL") != APPROVAL:
        raise ValueError("Explicit local approval required")
    if os.environ.get("OPENAI_LOG"):
        raise ValueError("SDK debug logging must be disabled")

    model = os.environ.get("AES_OPENAI_MODEL", "").strip()
    key = os.environ.get("OPENAI_API_KEY", "").strip()
    if not model or not key:
        raise ValueError("Explicit model and API credential required")
    for name in (
        "AES_CACHED_INPUT_USD_PER_MILLION",
        "AES_CACHE_WRITE_USD_PER_MILLION",
    ):
        if not os.environ.get(name, "").strip():
            raise ValueError("Explicit reviewed cache prices required")

    config = BudgetConfig(
        limit_pln=LIMIT,
        usd_to_pln=Decimal(os.environ["AES_USD_TO_PLN"]),
        price=TokenPrice(
            Decimal(os.environ["AES_INPUT_USD_PER_MILLION"]),
            Decimal(os.environ["AES_OUTPUT_USD_PER_MILLION"]),
            Decimal(os.environ["AES_CACHED_INPUT_USD_PER_MILLION"]),
            Decimal(os.environ["AES_CACHE_WRITE_USD_PER_MILLION"]),
        ),
        reserve_output_tokens=OUTPUT_BOUND,
    )
    minimum_prices = (
        (config.price.input_usd_per_million, Decimal("2")),
        (config.price.output_usd_per_million, Decimal("10")),
        (config.price.cached_input_usd_per_million, Decimal("0.10")),
        (config.price.cache_write_usd_per_million, Decimal("2.50")),
        (config.usd_to_pln, Decimal("5.50")),
    )

    if any(value is None or value < minimum for value, minimum in minimum_prices):
        raise ValueError("Pricing configuration below reviewed minimum")

    root = (Path.home() / ".aes-private").resolve()
    if root == REPO or REPO in root.parents:
        raise ValueError("Private state must be outside the repository")
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    ledger = root / "budget.sqlite3"
    marker = root / "smoke-attempt.json"
    result_path = root / "smoke-result.json"
    for path in (ledger, marker, result_path):
        if path.is_symlink():
            raise ValueError("Unexpected symbolic link")
    if result_path.exists():
        raise ValueError("Smoke result already exists")

    budget = BudgetController(ledger, config)
    if budget.estimate_pln(INPUT_BOUND, OUTPUT_BOUND) > budget.remaining_pln:
        raise ValueError("Insufficient budget for smoke test")

    registry = ProviderRegistry(
        approvals=(
            ProviderApproval(
                provider_id="openai",
                model_id=model,
                allowed_classifications=(DataClassification.SYNTHETIC,),
            ),
        )
    )
    # Exclusive durable attempt marker: no automatic retry, even after a crash.
    fd = os.open(marker, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as stream:
        json.dump({"case_id": "M001", "model_id": model}, stream)
        stream.flush()
        os.fsync(stream.fileno())

    with httpx.Client(
        trust_env=False, follow_redirects=False, timeout=120.0
    ) as transport:
        with OpenAI(
            api_key=key,
            base_url="https://api.openai.com/v1",
            max_retries=0,
            timeout=120.0,
            http_client=transport,
        ) as client:
            service = ExternalMethodologyService(
                provider=OpenAIProvider(
                    model_id=model,
                    client=client,
                    max_output_tokens=OUTPUT_BOUND,
                    reasoning_effort="medium",
                ),
                registry=registry,
                budget=budget,
                input_token_bound=INPUT_BOUND,
            )
            result = service.assess(
                smoke_context(),
                ProcessingRequest(
                    classification=DataClassification.SYNTHETIC,
                    mode=ProcessingMode.API,
                    processing_authorized=True,
                    provider_approved=True,
                ),
                JournalConfig(journal_name="Synthetic smoke", external_ai_allowed=True),
            )
    summary = {
        "case_id": "M001",
        "model_id": model,
        "input_tokens": result.input_tokens,
        "output_tokens": result.output_tokens,
        "cached_tokens": result.cached_tokens,
        "cache_write_tokens": result.cache_write_tokens,
        "reasoning_tokens": result.reasoning_tokens,
        "estimated_cost_pln": str(result.estimated_cost_pln),
        "status": "completed",
    }
    save(
        result_path,
        {
            **summary,
            "experiment_settings": service.experiment_settings(),
            "execution": result.execution.model_dump(mode="json"),
            "response": result.assessment.model_dump(mode="json"),
        },
    )
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--execute", action="store_true")
    args = parser.parse_args()
    if not args.execute:
        print(json.dumps({"mode": "dry_run", "case_id": "M001", "api_calls": 0}))
        return 0
    try:
        print(json.dumps(execute_once()))
    except Exception:
        # Never display SDK exceptions, keys or source payloads.
        print("Smoke test stopped. Review private ledger and attempt marker.")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
