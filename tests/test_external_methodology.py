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


@pytest.fixture
def setup(tmp_path):
    client = Mock()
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
