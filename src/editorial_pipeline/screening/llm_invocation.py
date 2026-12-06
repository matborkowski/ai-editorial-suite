"""Default-deny invocation boundary for the offline methodology MVP."""

from pydantic import ValidationError

from src.editorial_pipeline.privacy_models import (
    DataClassification,
    ProcessingMode,
    ProcessingRequest,
)
from src.editorial_pipeline.privacy_policy import (
    PrivacyPolicyError,
    require_authorization,
)
from src.editorial_pipeline.screening.llm_models import LLMAssessmentResponse
from src.editorial_pipeline.screening.llm_provider import FakeLLMProvider, LLMProvider
from src.editorial_pipeline.screening.llm_request import MethodologyRequest
from src.editorial_pipeline.screening_models import JournalConfig


class LLMInvocationDenied(PermissionError):
    """Sanitized denial of a methodology provider invocation."""


def invoke_demo_methodology(
    provider: LLMProvider,
    methodology_request: MethodologyRequest,
    processing_request: ProcessingRequest,
    config: JournalConfig,
) -> LLMAssessmentResponse:
    """Invoke only the built-in fake on declared synthetic DEMO material.

    This is an application-level boundary, not a sandbox or proof of document
    origin. No real provider is approved, even with permissive policy flags.
    Reevaluate policy and validate the envelope before dispatch.
    """
    try:
        decision = require_authorization(processing_request, config)
    except (PrivacyPolicyError, ValidationError):
        raise LLMInvocationDenied("LLM processing authorization denied") from None

    if (
        not decision.authorized
        or decision.mode != ProcessingMode.DEMO
        or decision.classification != DataClassification.SYNTHETIC
        or decision.external_transfer_allowed
    ):
        raise LLMInvocationDenied("Only synthetic demo LLM processing is supported")

    # Provider identifiers and protocol conformance are not trust credentials.
    # Restrict dispatch to the actual built-in implementation, not subclasses.
    if type(provider) is not FakeLLMProvider:
        raise LLMInvocationDenied("Provider is not approved for offline demo")

    try:
        validated_request = MethodologyRequest.model_validate(methodology_request)
    except ValidationError:
        raise LLMInvocationDenied("Invalid methodology request") from None

    # Do not dispatch through a caller-supplied instance method override.
    return FakeLLMProvider.assess_methodology(provider, validated_request)
