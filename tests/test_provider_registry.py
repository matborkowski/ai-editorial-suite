import pytest
from pydantic import ValidationError

from src.editorial_pipeline.privacy_models import (
    DataClassification,
    ProcessingMode,
    ProcessingRequest,
)
from src.editorial_pipeline.screening.provider_registry import (
    ProviderApproval,
    ProviderApprovalDenied,
    ProviderRegistry,
    authorize_external_provider,
)
from src.editorial_pipeline.screening_models import JournalConfig


@pytest.fixture
def approval():
    return ProviderApproval(
        provider_id="openai",
        model_id="gpt-6.2-sol",
        allowed_classifications=(
            DataClassification.SYNTHETIC,
            DataClassification.PUBLIC,
        ),
    )


@pytest.fixture
def registry(approval):
    return ProviderRegistry(approvals=(approval,))


@pytest.fixture
def api_request():
    return ProcessingRequest(
        classification=DataClassification.SYNTHETIC,
        mode=ProcessingMode.API,
        processing_authorized=True,
        provider_approved=True,
    )


@pytest.fixture
def journal():
    return JournalConfig(
        journal_name="Synthetic Journal",
        external_ai_allowed=True,
    )


def test_empty_registry_denies_every_provider():
    with pytest.raises(ProviderApprovalDenied):
        ProviderRegistry().require_approval(
            provider_id="openai",
            model_id="gpt-6.2-sol",
            classification=DataClassification.SYNTHETIC,
        )


def test_exact_provider_and_model_are_approved(registry):
    result = registry.require_approval(
        provider_id="openai",
        model_id="gpt-6.2-sol",
        classification=DataClassification.SYNTHETIC,
    )
    assert result.provider_id == "openai"


@pytest.mark.parametrize(
    ("provider_id", "model_id"),
    [("other", "gpt-6.2-sol"), ("openai", "other-model")],
)
def test_wrong_provider_or_model_is_denied(registry, provider_id, model_id):
    with pytest.raises(ProviderApprovalDenied):
        registry.require_approval(
            provider_id=provider_id,
            model_id=model_id,
            classification=DataClassification.SYNTHETIC,
        )


def test_disabled_approval_is_denied(approval):
    registry = ProviderRegistry(
        approvals=(approval.model_copy(update={"enabled": False}),)
    )
    with pytest.raises(ProviderApprovalDenied):
        registry.require_approval(
            provider_id="openai",
            model_id="gpt-6.2-sol",
            classification=DataClassification.SYNTHETIC,
        )


def test_confidential_data_is_not_approved_by_default(registry):
    with pytest.raises(ProviderApprovalDenied):
        registry.require_approval(
            provider_id="openai",
            model_id="gpt-6.2-sol",
            classification=DataClassification.CONFIDENTIAL,
        )


def test_unknown_classification_cannot_be_approved():
    with pytest.raises(ValidationError):
        ProviderApproval(
            provider_id="openai",
            model_id="gpt-6.2-sol",
            allowed_classifications=(DataClassification.UNKNOWN,),
        )


def test_duplicate_approval_pair_is_rejected(approval):
    with pytest.raises(ValidationError):
        ProviderRegistry(approvals=(approval, approval))


def test_external_authorization_requires_journal_and_registry(
    registry, api_request, journal
):
    approval = authorize_external_provider(
        processing_request=api_request,
        journal_config=journal,
        registry=registry,
        provider_id="openai",
        model_id="gpt-6.2-sol",
    )
    assert approval.model_id == "gpt-6.2-sol"


def test_caller_boolean_alone_does_not_approve_provider(api_request, journal):
    with pytest.raises(ProviderApprovalDenied):
        authorize_external_provider(
            processing_request=api_request,
            journal_config=journal,
            registry=ProviderRegistry(),
            provider_id="openai",
            model_id="gpt-6.2-sol",
        )


def test_journal_external_permission_is_required(registry, api_request):
    denied_journal = JournalConfig(journal_name="No external AI")
    with pytest.raises(ProviderApprovalDenied):
        authorize_external_provider(
            processing_request=api_request,
            journal_config=denied_journal,
            registry=registry,
            provider_id="openai",
            model_id="gpt-6.2-sol",
        )


def test_demo_mode_cannot_authorize_external_provider(registry, journal):
    request = ProcessingRequest(
        classification=DataClassification.SYNTHETIC,
        mode=ProcessingMode.DEMO,
        processing_authorized=True,
        provider_approved=True,
    )
    with pytest.raises(ProviderApprovalDenied):
        authorize_external_provider(
            processing_request=request,
            journal_config=journal,
            registry=registry,
            provider_id="openai",
            model_id="gpt-6.2-sol",
        )


def test_registry_is_immutable(registry):
    with pytest.raises(ValidationError):
        registry.approvals = ()
