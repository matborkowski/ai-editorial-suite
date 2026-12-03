
from src.editorial_pipeline.screening_models import JournalConfig

from src.editorial_pipeline.privacy_models import (
    DataClassification,
    ProcessingMode,
    ProcessingRequest,
    PolicyDecision,
    PolicyViolation,
)


class PrivacyPolicyError(PermissionError):
    """Raised when processing is not authorized."""

    def __init__(self, decision: PolicyDecision):
        self.decision = decision

        reasons = ", ".join(
            violation.value
            for violation in decision.violations
        )

        super().__init__(
            f"Processing denied: {reasons}"
        )


def evaluate_policy(
    request: ProcessingRequest,
    config: JournalConfig,
) -> PolicyDecision:

    # Revalidate even existing model instances: model_copy(update=...) and
    # model_construct() can bypass Pydantic's normal input validation.
    config = JournalConfig.model_validate(config)

    violations = []

    # --- DATA CLASSIFICATION ---

    if request.classification == DataClassification.UNKNOWN:
        violations.append(
            PolicyViolation.UNKNOWN_CLASSIFICATION
        )

    # --- PROCESSING AUTHORIZATION ---

    if (
        request.classification != DataClassification.SYNTHETIC
        and not request.processing_authorized
    ):
        violations.append(
            PolicyViolation.PROCESSING_NOT_AUTHORIZED
        )

    # --- DEMO MODE ---

    if request.mode == ProcessingMode.DEMO:

        if (
            request.classification
            == DataClassification.CONFIDENTIAL
        ):
            violations.append(
                PolicyViolation.CONFIDENTIAL_DEMO
            )

    # --- LOCAL MODE ---

    elif request.mode == ProcessingMode.LOCAL:

        if not config.local_ai_allowed:
            violations.append(
                PolicyViolation.LOCAL_AI_NOT_ALLOWED
            )

    # --- EXTERNAL API MODE ---

    elif request.mode == ProcessingMode.API:

        if not config.external_ai_allowed:
            violations.append(
                PolicyViolation.EXTERNAL_AI_NOT_ALLOWED
            )

        if not request.provider_approved:
            violations.append(
                PolicyViolation.PROVIDER_NOT_APPROVED
            )

    # --- FINAL POLICY DECISION ---

    authorized = not violations

    external_transfer_allowed = (
        authorized
        and request.mode == ProcessingMode.API
    )

    return PolicyDecision(
        authorized=authorized,
        mode=request.mode,
        classification=request.classification,
        violations=tuple(violations),
        external_transfer_allowed=external_transfer_allowed,
    )


def require_authorization(
    request: ProcessingRequest,
    config: JournalConfig,
) -> PolicyDecision:

    decision = evaluate_policy(request, config)

    if not decision.authorized:
        raise PrivacyPolicyError(decision)

    return decision
