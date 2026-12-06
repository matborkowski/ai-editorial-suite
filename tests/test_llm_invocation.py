import pytest

from src.editorial_pipeline.privacy_models import (
    DataClassification,
    ProcessingMode,
    ProcessingRequest,
)
from src.editorial_pipeline.screening.context_builder import AssessmentContext
from src.editorial_pipeline.screening.llm_invocation import (
    LLMInvocationDenied,
    invoke_demo_methodology,
)
from src.editorial_pipeline.screening.llm_models import LLMAssessmentResponse
from src.editorial_pipeline.screening.llm_provider import FakeLLMProvider
from src.editorial_pipeline.screening.llm_request import build_methodology_request
from src.editorial_pipeline.screening_models import (
    AssessmentStatus,
    BlockType,
    JournalConfig,
    TextBlock,
)


@pytest.fixture
def envelope():
    return build_methodology_request(
        AssessmentContext(
            assessment="methodology",
            manuscript_id="SYNTHETIC",
            blocks=(
                TextBlock(
                    block_id="B1",
                    section="methods",
                    block_type=BlockType.PARAGRAPH,
                    text="Synthetic methods.",
                ),
            ),
        )
    )


@pytest.fixture
def provider():
    return FakeLLMProvider(
        LLMAssessmentResponse(status=AssessmentStatus.NO_ISSUES_DETECTED)
    )


@pytest.fixture
def demo():
    return ProcessingRequest(classification=DataClassification.SYNTHETIC)


@pytest.fixture
def config():
    return JournalConfig(journal_name="Synthetic Journal")


def test_demo_invocation_with_default_deny_journal_flags(
    provider, envelope, demo, config
):
    result = invoke_demo_methodology(provider, envelope, demo, config)

    assert result.status == AssessmentStatus.NO_ISSUES_DETECTED
    assert provider.call_count == 1
    assert provider.last_request == envelope


@pytest.mark.parametrize("classification", list(DataClassification))
@pytest.mark.parametrize("mode", list(ProcessingMode))
def test_only_synthetic_demo_allowed_even_with_permissive_flags(
    provider, envelope, classification, mode
):
    request = ProcessingRequest(
        classification=classification,
        mode=mode,
        processing_authorized=True,
        provider_approved=True,
    )
    config = JournalConfig(
        journal_name="Synthetic Journal",
        local_ai_allowed=True,
        external_ai_allowed=True,
    )

    if classification == DataClassification.SYNTHETIC and mode == ProcessingMode.DEMO:
        invoke_demo_methodology(provider, envelope, request, config)
        assert provider.call_count == 1
    else:
        with pytest.raises(LLMInvocationDenied):
            invoke_demo_methodology(provider, envelope, request, config)
        assert provider.call_count == 0
        assert provider.last_request is None


def test_revalidates_unchecked_processing_request(provider, envelope, demo, config):
    invalid = demo.model_copy(update={"processing_authorized": "SECRET"})
    with pytest.raises(LLMInvocationDenied, match="authorization denied") as exc:
        invoke_demo_methodology(provider, envelope, invalid, config)
    assert "SECRET" not in str(exc.value)
    assert provider.call_count == 0


def test_revalidates_unchecked_journal_config(provider, envelope, demo, config):
    invalid = config.model_copy(update={"external_ai_allowed": "true"})
    with pytest.raises(LLMInvocationDenied, match="authorization denied"):
        invoke_demo_methodology(provider, envelope, demo, invalid)
    assert provider.call_count == 0


def test_revalidates_unchecked_methodology_envelope(provider, envelope, demo, config):
    invalid = envelope.model_copy(update={"prompt_version": "UNTRUSTED"})
    with pytest.raises(LLMInvocationDenied, match="Invalid methodology request"):
        invoke_demo_methodology(provider, invalid, demo, config)
    assert provider.call_count == 0


def test_revalidates_nested_source_data(provider, envelope, demo, config):
    invalid_source = envelope.source_data.model_copy(update={"blocks": ()})
    invalid = envelope.model_copy(update={"source_data": invalid_source})
    with pytest.raises(LLMInvocationDenied, match="Invalid methodology request"):
        invoke_demo_methodology(provider, invalid, demo, config)
    assert provider.call_count == 0


def test_provider_id_spoofing_does_not_authorize_call(envelope, demo, config):
    class Impostor:
        provider_id = "fake"

        def assess_methodology(self, request):
            pytest.fail("Unapproved provider was called")

    with pytest.raises(LLMInvocationDenied, match="Provider is not approved"):
        invoke_demo_methodology(Impostor(), envelope, demo, config)


def test_fake_subclass_is_not_implicitly_approved(envelope, demo, config):
    class Subclass(FakeLLMProvider):
        def assess_methodology(self, request):
            pytest.fail("Unapproved subclass was called")

    provider = Subclass(
        LLMAssessmentResponse(status=AssessmentStatus.NO_ISSUES_DETECTED)
    )
    with pytest.raises(LLMInvocationDenied, match="Provider is not approved"):
        invoke_demo_methodology(provider, envelope, demo, config)
    assert provider.call_count == 0


def test_instance_method_override_is_not_dispatched(provider, envelope, demo, config):
    def unexpected_call(request):
        pytest.fail("Instance override was called")

    provider.assess_methodology = unexpected_call
    invoke_demo_methodology(provider, envelope, demo, config)
    assert provider.call_count == 1
