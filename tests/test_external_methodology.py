from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from src.editorial_pipeline.privacy_models import (
    DataClassification,
    ProcessingMode,
    ProcessingRequest,
)
from src.editorial_pipeline.screening.budget_controller import (
    BudgetConfig,
    BudgetController,
    BudgetError,
    TokenPrice,
)
from src.editorial_pipeline.screening.context_builder import AssessmentContext
from src.editorial_pipeline.screening.external_methodology import (
    ExternalMethodologyService,
)
from src.editorial_pipeline.screening.llm_invocation import LLMInvocationDenied
from src.editorial_pipeline.screening.llm_models import LLMAssessmentResponse
from src.editorial_pipeline.screening.llm_provider_openai import (
    OpenAIProvider,
    OpenAIProviderError,
)
from src.editorial_pipeline.screening.provider_registry import (
    ProviderApproval,
    ProviderRegistry,
)
from src.editorial_pipeline.screening_models import (
    AssessmentStatus,
    BlockType,
    JournalConfig,
    TextBlock,
)
from tests.sdk_stub import install_raw_response


@pytest.fixture
def setup(tmp_path):
    client = Mock()
    install_raw_response(client.responses)
    client.responses.parse.return_value = SimpleNamespace(
        status="completed",
        output_parsed=LLMAssessmentResponse(
            status=AssessmentStatus.NO_ISSUES_DETECTED,
            assessed_block_ids=("B1",),
        ),
        usage=SimpleNamespace(input_tokens=1000, output_tokens=500),
    )
    provider = OpenAIProvider(model_id="test-model", client=client)
    registry = ProviderRegistry(
        approvals=(
            ProviderApproval(
                provider_id="openai",
                model_id="test-model",
                allowed_classifications=(DataClassification.SYNTHETIC,),
            ),
        )
    )
    budget = BudgetController(
        tmp_path / "ledger.sqlite3",
        BudgetConfig(
            limit_pln=Decimal("100"),
            usd_to_pln=Decimal("4"),
            price=TokenPrice(Decimal("2"), Decimal("10")),
        ),
    )
    context = AssessmentContext(
        assessment="methodology",
        manuscript_id="synthetic",
        blocks=(
            TextBlock(
                block_id="B1",
                section="methods",
                block_type=BlockType.PARAGRAPH,
                text="Synthetic analytical procedure.",
            ),
        ),
    )
    request = ProcessingRequest(
        classification=DataClassification.SYNTHETIC,
        mode=ProcessingMode.API,
        processing_authorized=True,
        provider_approved=True,
    )
    config = JournalConfig(journal_name="Synthetic", external_ai_allowed=True)
    service = ExternalMethodologyService(
        provider=provider,
        registry=registry,
        budget=budget,
        input_token_bound=20000,
    )
    return SimpleNamespace(
        client=client,
        provider=provider,
        registry=registry,
        budget=budget,
        context=context,
        request=request,
        config=config,
        service=service,
    )


def test_success_settles_usage(setup):
    result = setup.service.assess(setup.context, setup.request, setup.config)
    assert result.input_tokens == 1000
    assert result.output_tokens == 500
    assert result.estimated_cost_pln == Decimal("0.028000")
    assert setup.budget.committed_pln == result.estimated_cost_pln
    setup.client.responses.parse.assert_called_once()


@pytest.mark.parametrize(
    "classification",
    [
        DataClassification.PUBLIC,
        DataClassification.CONFIDENTIAL,
        DataClassification.UNKNOWN,
    ],
)
def test_non_synthetic_denied(setup, classification):
    request = setup.request.model_copy(update={"classification": classification})
    with pytest.raises(LLMInvocationDenied):
        setup.service.assess(setup.context, request, setup.config)
    setup.client.responses.parse.assert_not_called()
    assert setup.budget.committed_pln == 0


@pytest.mark.parametrize("field", ["processing_authorized", "provider_approved"])
def test_missing_permission_denied(setup, field):
    request = setup.request.model_copy(update={field: False})
    with pytest.raises(LLMInvocationDenied):
        setup.service.assess(setup.context, request, setup.config)
    setup.client.responses.parse.assert_not_called()


def test_journal_denial(setup):
    config = setup.config.model_copy(update={"external_ai_allowed": False})
    with pytest.raises(LLMInvocationDenied):
        setup.service.assess(setup.context, setup.request, config)
    setup.client.responses.parse.assert_not_called()


def test_empty_registry_denies_call(setup):
    service = ExternalMethodologyService(
        provider=setup.provider,
        registry=ProviderRegistry(),
        budget=setup.budget,
        input_token_bound=20000,
    )
    with pytest.raises(LLMInvocationDenied):
        service.assess(setup.context, setup.request, setup.config)
    setup.client.responses.parse.assert_not_called()


def test_budget_denies_call(setup):
    setup.budget.reserve(input_tokens=12500000, output_tokens=0)
    with pytest.raises(BudgetError):
        setup.service.assess(setup.context, setup.request, setup.config)
    setup.client.responses.parse.assert_not_called()


def test_input_bound_denies_call(setup):
    service = ExternalMethodologyService(
        provider=setup.provider,
        registry=setup.registry,
        budget=setup.budget,
        input_token_bound=1,
    )
    with pytest.raises(LLMInvocationDenied):
        service.assess(setup.context, setup.request, setup.config)
    setup.client.responses.parse.assert_not_called()
    assert setup.budget.committed_pln == 0


def test_incomplete_response_still_settles(setup):
    setup.client.responses.parse.return_value.status = "incomplete"
    with pytest.raises(OpenAIProviderError):
        setup.service.assess(setup.context, setup.request, setup.config)
    assert setup.budget.committed_pln == Decimal("0.028000")


@pytest.mark.parametrize(
    "usage",
    [
        None,
        SimpleNamespace(
            input_tokens=-1,
            output_tokens=500,
        ),
    ],
)
def test_missing_or_invalid_usage_keeps_reservation(setup, usage):
    setup.client.responses.parse.return_value.usage = usage
    with pytest.raises(OpenAIProviderError):
        setup.service.assess(setup.context, setup.request, setup.config)
    assert setup.budget.committed_pln == Decimal("0.323840")


def test_transport_failure_keeps_reservation(setup):
    setup.client.responses.parse.side_effect = RuntimeError("secret content")
    with pytest.raises(OpenAIProviderError) as exc:
        setup.service.assess(setup.context, setup.request, setup.config)
    assert "secret content" not in str(exc.value)
    assert setup.budget.committed_pln == Decimal("0.323840")


def test_invalid_source_still_settles(setup):
    setup.client.responses.parse.return_value.output_parsed = LLMAssessmentResponse(
        status=AssessmentStatus.NO_ISSUES_DETECTED,
        assessed_block_ids=("unknown",),
    )
    with pytest.raises(OpenAIProviderError, match="rejected"):
        setup.service.assess(setup.context, setup.request, setup.config)
    assert setup.budget.committed_pln == Decimal("0.028000")


@pytest.fixture
def cache_setup(setup, tmp_path):
    setup.budget = BudgetController(
        tmp_path / "cache-ledger.sqlite3",
        BudgetConfig(
            limit_pln=Decimal("100"),
            usd_to_pln=Decimal("5.50"),
            price=TokenPrice(
                Decimal("2"),
                Decimal("10"),
                Decimal("0.10"),
                Decimal("2.50"),
            ),
        ),
    )

    setup.service = ExternalMethodologyService(
        provider=setup.provider,
        registry=setup.registry,
        budget=setup.budget,
        input_token_bound=20000,
    )

    setup.client.responses.parse.return_value.usage = SimpleNamespace(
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

    return setup


def test_detailed_usage_reaches_ledger(cache_setup):
    env = cache_setup

    result = env.service.assess(env.context, env.request, env.config)

    assert result.input_tokens == 2000
    assert result.output_tokens == 600
    assert result.cached_tokens == 500
    assert result.cache_write_tokens == 1000
    assert result.reasoning_tokens == 300
    assert result.estimated_cost_pln == Decimal("0.052525")
    assert env.budget.committed_pln == result.estimated_cost_pln

    with env.budget._connect() as connection:
        row = connection.execute(
            """
            SELECT actual_input_tokens, actual_output_tokens,
                   cached_tokens, cache_write_tokens,
                   reasoning_tokens, status
            FROM budget_entries
            """
        ).fetchone()

    assert row == (2000, 600, 500, 1000, 300, "settled")


def test_incomplete_response_preserves_detailed_usage(cache_setup):
    env = cache_setup
    env.client.responses.parse.return_value.status = "incomplete"

    with pytest.raises(OpenAIProviderError):
        env.service.assess(env.context, env.request, env.config)

    assert env.budget.committed_pln == Decimal("0.052525")

    with env.budget._connect() as connection:
        row = connection.execute(
            """
            SELECT cached_tokens, cache_write_tokens,
                   reasoning_tokens, status
            FROM budget_entries
            """
        ).fetchone()

    assert row == (500, 1000, 300, "settled")


def test_missing_details_use_conservative_cost(cache_setup):
    env = cache_setup
    env.client.responses.parse.return_value.usage = SimpleNamespace(
        input_tokens=1271,
        output_tokens=614,
    )

    result = env.service.assess(env.context, env.request, env.config)

    assert result.cached_tokens is None
    assert result.cache_write_tokens is None
    assert result.reasoning_tokens is None
    assert result.estimated_cost_pln == Decimal("0.051247")


def test_unpriced_cache_usage_blocks_future_dispatch(setup):
    setup.client.responses.parse.return_value.usage = SimpleNamespace(
        input_tokens=1000,
        output_tokens=500,
        input_tokens_details=SimpleNamespace(
            cached_tokens=100,
            cache_write_tokens=500,
        ),
    )

    with pytest.raises(BudgetError, match="reconciliation"):
        setup.service.assess(setup.context, setup.request, setup.config)

    assert setup.budget.committed_pln == Decimal("0.323840")

    with setup.budget._connect() as connection:
        status = connection.execute("SELECT status FROM budget_entries").fetchone()

    assert status == ("uncertain",)

    with pytest.raises(BudgetError, match="reconciliation"):
        setup.service.assess(setup.context, setup.request, setup.config)

    setup.client.responses.parse.assert_called_once()


def test_budget_overrun_remains_recorded(cache_setup):
    env = cache_setup
    env.client.responses.parse.return_value.usage = SimpleNamespace(
        input_tokens=2000,
        output_tokens=50000,
        input_tokens_details=SimpleNamespace(
            cached_tokens=0,
            cache_write_tokens=0,
        ),
    )

    with pytest.raises(BudgetError, match="reconciliation"):
        env.service.assess(env.context, env.request, env.config)

    with env.budget._connect() as connection:
        row = connection.execute(
            """
            SELECT status, actual_pln, reserved_pln
            FROM budget_entries
            """
        ).fetchone()

    assert row[0] == "settled"
    assert Decimal(row[1]) > Decimal(row[2])

    with pytest.raises(BudgetError, match="reconciliation"):
        env.service.assess(env.context, env.request, env.config)

    env.client.responses.parse.assert_called_once()


def test_dispatch_write_failure_prevents_api_call(setup, monkeypatch):
    def fail(*args, **kwargs):
        raise BudgetError("Simulated write failure")

    monkeypatch.setattr(setup.budget, "begin_dispatch", fail)

    with pytest.raises(BudgetError):
        setup.service.assess(setup.context, setup.request, setup.config)

    setup.client.responses.parse.assert_not_called()


def test_double_write_failure_preserves_dispatch_block(setup, monkeypatch):
    def fail(*args, **kwargs):
        raise BudgetError("Simulated write failure")

    monkeypatch.setattr(setup.budget, "settle", fail)
    monkeypatch.setattr(setup.budget, "mark_uncertain", fail)

    with pytest.raises(BudgetError, match="reconciliation"):
        setup.service.assess(setup.context, setup.request, setup.config)

    restarted = BudgetController(
        setup.budget.database_path,
        setup.budget.config,
    )

    with pytest.raises(BudgetError, match="reconciliation"):
        restarted.reserve(input_tokens=10000)

    with setup.budget._connect() as connection:
        row = connection.execute(
            "SELECT status, dispatch_started FROM budget_entries"
        ).fetchone()

    assert row == ("reserved", 1)
    setup.client.responses.parse.assert_called_once()


def test_explicit_cache_policy(setup):
    setup.service.assess(setup.context, setup.request, setup.config)

    options = setup.client.responses.parse.call_args.kwargs

    assert options["prompt_cache_options"] == {
        "mode": "implicit",
        "ttl": "30m",
    }

    assert options["store"] is False
    assert options["service_tier"] == "default"


def test_experiment_settings_include_cache_policy(setup):
    settings = setup.service.experiment_settings()

    assert settings["provider"]["prompt_cache_options"] == {
        "mode": "implicit",
        "ttl": "30m",
    }
