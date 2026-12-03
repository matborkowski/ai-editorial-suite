from itertools import product

import pytest
from pydantic import ValidationError

from src.editorial_pipeline.privacy_models import (
    DataClassification,
    PolicyViolation,
    ProcessingMode,
    ProcessingRequest,
)
from src.editorial_pipeline.privacy_policy import (
    PrivacyPolicyError,
    evaluate_policy,
    require_authorization,
)
from src.editorial_pipeline.screening_models import JournalConfig

# --- EXHAUSTIVE POLICY MATRIX ---


POLICY_CASES = list(
    product(
        list(DataClassification),
        list(ProcessingMode),
        [False, True],
        [False, True],
        [False, True],
        [False, True],
    )
)


@pytest.mark.parametrize(
    (
        "classification",
        "mode",
        "processing_authorized",
        "provider_approved",
        "local_ai_allowed",
        "external_ai_allowed",
    ),
    POLICY_CASES,
)
def test_policy_matrix(
    classification,
    mode,
    processing_authorized,
    provider_approved,
    local_ai_allowed,
    external_ai_allowed,
):
    request = ProcessingRequest(
        classification=classification,
        mode=mode,
        processing_authorized=processing_authorized,
        provider_approved=provider_approved,
    )

    config = JournalConfig(
        journal_name="Test Journal",
        local_ai_allowed=local_ai_allowed,
        external_ai_allowed=external_ai_allowed,
    )

    decision = evaluate_policy(request, config)

    eligible_data = {
        DataClassification.SYNTHETIC,
    }

    if processing_authorized:
        eligible_data.update(
            {
                DataClassification.PUBLIC,
                DataClassification.CONFIDENTIAL,
            }
        )

    if mode == ProcessingMode.DEMO:
        expected = classification in (eligible_data - {DataClassification.CONFIDENTIAL})

    elif mode == ProcessingMode.LOCAL:
        expected = classification in eligible_data and local_ai_allowed

    else:
        expected = (
            classification in eligible_data
            and external_ai_allowed
            and provider_approved
        )

    assert decision.authorized == expected

    assert decision.external_transfer_allowed == (
        expected and mode == ProcessingMode.API
    )

    assert decision.classification == classification
    assert decision.mode == mode

    assert bool(decision.violations) == (not expected)

    assert decision.human_authorization_required is True


# --- DEFAULT SECURITY SETTINGS ---


def test_default_request_is_denied():
    request = ProcessingRequest()

    config = JournalConfig(
        journal_name="Test Journal",
    )

    decision = evaluate_policy(request, config)

    assert decision.authorized is False
    assert decision.external_transfer_allowed is False

    assert PolicyViolation.UNKNOWN_CLASSIFICATION in decision.violations


def test_default_journal_permissions():
    config = JournalConfig(
        journal_name="Test Journal",
    )

    assert config.local_ai_allowed is False
    assert config.external_ai_allowed is False


# --- POLICY VIOLATIONS ---


def test_confidential_demo_is_denied():
    request = ProcessingRequest(
        classification="confidential",
        mode="demo",
        processing_authorized=True,
    )

    config = JournalConfig(
        journal_name="Test Journal",
    )

    decision = evaluate_policy(request, config)

    assert decision.authorized is False

    assert PolicyViolation.CONFIDENTIAL_DEMO in decision.violations


def test_confidential_api_multiple_violations():
    request = ProcessingRequest(
        classification="confidential",
        mode="api",
    )

    config = JournalConfig(
        journal_name="Test Journal",
    )

    decision = evaluate_policy(request, config)

    expected = {
        PolicyViolation.PROCESSING_NOT_AUTHORIZED,
        PolicyViolation.EXTERNAL_AI_NOT_ALLOWED,
        PolicyViolation.PROVIDER_NOT_APPROVED,
    }

    assert set(decision.violations) == expected
    assert decision.authorized is False


def test_local_ai_not_allowed():
    request = ProcessingRequest(
        classification="synthetic",
        mode="local",
    )

    config = JournalConfig(
        journal_name="Test Journal",
    )

    decision = evaluate_policy(request, config)

    assert decision.violations == (PolicyViolation.LOCAL_AI_NOT_ALLOWED,)


def test_unknown_classification_with_all_permissions():
    request = ProcessingRequest(
        classification="unknown",
        mode="api",
        processing_authorized=True,
        provider_approved=True,
    )

    config = JournalConfig(
        journal_name="Test Journal",
        local_ai_allowed=True,
        external_ai_allowed=True,
    )

    decision = evaluate_policy(request, config)

    assert decision.authorized is False
    assert decision.external_transfer_allowed is False

    assert PolicyViolation.UNKNOWN_CLASSIFICATION in decision.violations


# --- ENFORCEMENT ---


def test_require_authorization_allows_valid_request():
    request = ProcessingRequest(
        classification="synthetic",
        mode="demo",
    )

    config = JournalConfig(
        journal_name="Test Journal",
    )

    decision = require_authorization(request, config)

    assert decision.authorized is True


def test_require_authorization_blocks_invalid_request():
    request = ProcessingRequest(
        classification="confidential",
        mode="api",
    )

    config = JournalConfig(
        journal_name="Test Journal",
    )

    with pytest.raises(
        PrivacyPolicyError,
        match="Processing denied",
    ) as exc_info:
        require_authorization(request, config)

    assert exc_info.value.decision.authorized is False


# --- INPUT VALIDATION ---


def test_invalid_classification():
    with pytest.raises(ValidationError):
        ProcessingRequest(
            classification="unrestricted",
        )


def test_invalid_processing_mode():
    with pytest.raises(ValidationError):
        ProcessingRequest(
            mode="unrestricted",
        )


@pytest.mark.parametrize(
    "value",
    ["true", "false", 1, 0],
)
def test_strict_authorization_boolean(value):
    with pytest.raises(ValidationError):
        ProcessingRequest(
            processing_authorized=value,
        )


@pytest.mark.parametrize(
    "value",
    ["true", "false", 1, 0],
)
def test_strict_provider_boolean(value):
    with pytest.raises(ValidationError):
        ProcessingRequest(
            provider_approved=value,
        )


def test_unknown_request_field():
    with pytest.raises(ValidationError):
        ProcessingRequest(
            bypass_security=True,
        )


# --- IMMUTABILITY ---


def test_processing_request_is_immutable():
    request = ProcessingRequest(
        classification="confidential",
        mode="api",
    )

    with pytest.raises(ValidationError):
        request.processing_authorized = True


def test_policy_decision_is_immutable():
    request = ProcessingRequest()

    config = JournalConfig(
        journal_name="Test Journal",
    )

    decision = evaluate_policy(request, config)

    with pytest.raises(ValidationError):
        decision.authorized = True


@pytest.mark.parametrize(
    "updates",
    [
        {"processing_authorized": "false"},
        {"processing_authorized": 1},
        {"provider_approved": "false"},
        {"provider_approved": 1},
        {"classification": "unrestricted"},
        {"mode": "unrestricted"},
    ],
)
@pytest.mark.parametrize("construction", ["copy", "construct"])
def test_policy_revalidates_request_instances(updates, construction):
    request = ProcessingRequest(
        classification="public",
        mode="api",
        processing_authorized=True,
        provider_approved=True,
    )
    if construction == "copy":
        invalid = request.model_copy(update=updates)
    else:
        invalid = ProcessingRequest.model_construct(**(request.model_dump() | updates))
    config = JournalConfig(journal_name="Synthetic", external_ai_allowed=True)
    with pytest.raises(ValidationError):
        evaluate_policy(invalid, config)
