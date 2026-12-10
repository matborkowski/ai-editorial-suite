import json
from dataclasses import replace
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from scientific_benchmark.benchmark_runner import load_cases, run, to_context
from src.editorial_pipeline.privacy_models import DataClassification, ProcessingRequest
from src.editorial_pipeline.screening.budget_controller import (
    BudgetConfig,
    BudgetController,
    TokenPrice,
)
from src.editorial_pipeline.screening.external_methodology import (
    ExternalMethodologyService,
)
from src.editorial_pipeline.screening.llm_models import LLMAssessmentResponse
from src.editorial_pipeline.screening.llm_provider_openai import OpenAIProvider
from src.editorial_pipeline.screening.provider_registry import (
    ProviderApproval,
    ProviderRegistry,
)
from src.editorial_pipeline.screening_models import AssessmentStatus, JournalConfig


@pytest.fixture
def env(tmp_path):
    client = Mock()
    client.responses.parse.return_value = SimpleNamespace(
        status="completed",
        model="test-model-snapshot",
        id="resp_benchmark_test",
        output_parsed=LLMAssessmentResponse(
            status=AssessmentStatus.NO_ISSUES_DETECTED,
            assessed_block_ids=("b001",),
        ),
        usage=SimpleNamespace(input_tokens=1000, output_tokens=500),
    )
    budget = BudgetController(
        tmp_path / "ledger.sqlite3",
        BudgetConfig(
            limit_pln=Decimal("100"),
            usd_to_pln=Decimal("4"),
            price=TokenPrice(Decimal("2"), Decimal("10")),
        ),
    )
    service = ExternalMethodologyService(
        provider=OpenAIProvider(model_id="test-model", client=client),
        registry=ProviderRegistry(
            approvals=(
                ProviderApproval(
                    provider_id="openai",
                    model_id="test-model",
                    allowed_classifications=(DataClassification.SYNTHETIC,),
                ),
            )
        ),
        budget=budget,
        input_token_bound=20000,
    )
    return SimpleNamespace(
        client=client,
        budget=budget,
        service=service,
        options=dict(
            request=ProcessingRequest(
                classification="synthetic",
                mode="api",
                processing_authorized=True,
                provider_approved=True,
            ),
            config=JournalConfig(journal_name="Synthetic", external_ai_allowed=True),
            split="development",
            checkpoint=tmp_path / "checkpoint.json",
            max_calls=1,
        ),
    )


@pytest.mark.parametrize(("split", "count"), [("development", 20), ("test", 40)])
def test_fixtures(split, count):
    cases = load_cases(split)
    assert len(cases) == count
    for case in cases:
        assert to_context(case).blocks[0].text == case["blocks"][0]["text"]


def test_run_records_usage_without_adjudication(env):
    state = run(env.service, **env.options)
    record = state["records"][0]
    assert record["status"] == "completed"
    assert record["execution"]["resolved_model_id"] == "test-model-snapshot"
    assert record["execution"]["response_id"] == "resp_benchmark_test"
    assert record["adjudicated"] is False
    assert record["fabricated_data"] is None
    assert (
        Decimal(record["estimated_cost_pln"])
        == env.budget.committed_pln
        == Decimal("0.028000")
    )
    payload = str(env.client.responses.parse.call_args)
    assert "scientific_rationale" not in payload
    assert "expected_class" not in payload
    assert "expected_issue" not in payload
    assert "M001" not in payload


def test_resume_does_not_repeat_completed_run(env):
    first = run(env.service, **env.options)
    second = run(env.service, **env.options)
    assert len(second["records"]) == 2
    assert first["records"][0] == second["records"][0]
    assert second["records"][1]["run"] == 2
    assert env.client.responses.parse.call_count == 2


def test_failure_halts_and_blocks_resume(env):
    env.client.responses.parse.side_effect = RuntimeError("secret marker")
    state = run(env.service, **env.options)
    assert state["records"][0]["status"] == "unresolved"
    assert "secret marker" not in str(state)
    with pytest.raises(ValueError, match="Unresolved"):
        run(env.service, **env.options)
    assert env.client.responses.parse.call_count == 1


def test_split_change_rejected(env):
    run(env.service, **env.options)
    with pytest.raises(ValueError, match="identity"):
        run(env.service, **dict(env.options, split="test"))
    assert env.client.responses.parse.call_count == 1


def test_permission_required(env):
    request = env.options["request"].model_copy(update={"provider_approved": False})
    with pytest.raises(ValueError, match="authorization"):
        run(env.service, **dict(env.options, request=request))
    env.client.responses.parse.assert_not_called()


def test_no_implicit_call_limit(env):
    with pytest.raises(ValueError, match="max_calls"):
        run(env.service, **dict(env.options, max_calls=0))
    env.client.responses.parse.assert_not_called()


@pytest.mark.parametrize(
    ("target", "field", "value"),
    [
        ("provider", "_reasoning_effort", "high"),
        ("provider", "_max_output_tokens", 2048),
        ("service", "_input_token_bound", 21000),
        ("budget", "usd_to_pln", Decimal("5.50")),
        ("budget", "limit_pln", Decimal("90")),
        ("price", "output_usd_per_million", Decimal("12")),
        ("price", "input_usd_per_million", Decimal("3")),
        ("budget", "reserve_output_tokens", 2048),
        ("ledger", "database_path", "other.sqlite3"),
    ],
)
def test_changed_experiment_settings_block_resume(env, target, field, value):
    run(env.service, **env.options)
    if target == "provider":
        setattr(env.service._provider, field, value)
    elif target == "service":
        setattr(env.service, field, value)
    elif target == "budget":
        env.budget.config = replace(env.budget.config, **{field: value})
    elif target == "price":
        price = replace(env.budget.config.price, **{field: value})
        env.budget.config = replace(env.budget.config, price=price)
    else:
        setattr(env.budget, field, value)
    with pytest.raises(ValueError, match="identity"):
        run(env.service, **env.options)
    assert env.client.responses.parse.call_count == 1


def test_legacy_checkpoint_cannot_resume(env):
    state = run(env.service, **env.options)
    del state["identity"]["checkpoint_version"]
    del state["identity"]["experiment_settings"]
    env.options["checkpoint"].write_text(json.dumps(state), encoding="utf-8")
    with pytest.raises(ValueError, match="identity"):
        run(env.service, **env.options)
    assert env.client.responses.parse.call_count == 1


def test_reported_model_drift_stops_and_prevents_resume(env):
    run(env.service, **env.options)
    env.client.responses.parse.return_value.model = "different-snapshot"
    state = run(env.service, **dict(env.options, max_calls=5))
    assert len(state["records"]) == 2
    assert env.client.responses.parse.call_count == 2
    with pytest.raises(ValueError, match="model changed"):
        run(env.service, **env.options)
    assert env.client.responses.parse.call_count == 2


def test_batch_size_can_change_without_invalidating_identity(env):
    run(env.service, **env.options)
    state = run(env.service, **dict(env.options, max_calls=2))
    assert len(state["records"]) == 3
    assert env.client.responses.parse.call_count == 3


def test_settings_changed_during_run_prevents_next_dispatch(env):
    response = env.client.responses.parse.return_value

    def change_settings(**kwargs):
        env.service._provider._reasoning_effort = "high"
        return response

    env.client.responses.parse.side_effect = change_settings
    state = run(env.service, **dict(env.options, max_calls=3))
    assert state["records"][-1]["status"] == "unresolved"
    assert env.client.responses.parse.call_count == 1


def test_checkpoint_records_detailed_usage(env):
    env.budget.config = replace(
        env.budget.config,
        price=TokenPrice(
            Decimal("2"),
            Decimal("10"),
            Decimal("0.10"),
            Decimal("2.50"),
        ),
    )

    env.client.responses.parse.return_value.usage = SimpleNamespace(
        input_tokens=2000,
        output_tokens=600,
        input_tokens_details=SimpleNamespace(
            cached_tokens=500,
            cache_write_tokens=1000,
        ),
        output_tokens_details=SimpleNamespace(
            reasoning_tokens=300,
        ),
    )

    state = run(env.service, **env.options)
    record = state["records"][0]

    assert state["identity"]["checkpoint_version"] == 3
    assert record["cached_tokens"] == 500
    assert record["cache_write_tokens"] == 1000
    assert record["reasoning_tokens"] == 300
    assert record["estimated_cost_pln"] == "0.038200"


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("cached_input_usd_per_million", Decimal("0.20")),
        ("cache_write_usd_per_million", Decimal("5.00")),
    ],
)
def test_cache_price_change_blocks_resume(env, field, value):
    env.budget.config = replace(
        env.budget.config,
        price=TokenPrice(
            Decimal("2"),
            Decimal("10"),
            Decimal("0.10"),
            Decimal("2.50"),
        ),
    )

    run(env.service, **env.options)

    env.budget.config = replace(
        env.budget.config,
        price=replace(
            env.budget.config.price,
            **{field: value},
        ),
    )

    with pytest.raises(ValueError, match="identity"):
        run(env.service, **env.options)

    assert env.client.responses.parse.call_count == 1
