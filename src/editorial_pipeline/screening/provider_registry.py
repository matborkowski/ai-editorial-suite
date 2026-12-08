"""Explicit, default-deny registry for external LLM provider approvals.

The registry is deployment configuration, not a user-controlled request field.
An entry approves one exact provider/model pair for explicitly listed data
classifications. An empty registry approves nothing.
"""

from pydantic import BaseModel, ConfigDict, Field, model_validator

from src.editorial_pipeline.privacy_models import (
    DataClassification,
    PolicyDecision,
    ProcessingMode,
    ProcessingRequest,
)
from src.editorial_pipeline.privacy_policy import (
    PrivacyPolicyError,
    require_authorization,
)
from src.editorial_pipeline.screening_models import JournalConfig


class ProviderApproval(BaseModel):
    """Approval for one exact external provider/model combination."""

    model_config = ConfigDict(
        extra="forbid", strict=True, frozen=True, revalidate_instances="always"
    )

    provider_id: str = Field(min_length=1, max_length=64, pattern=r"^[a-z0-9_-]+$")
    model_id: str = Field(min_length=1, max_length=128)
    enabled: bool = True
    allowed_classifications: tuple[DataClassification, ...] = Field(
        min_length=1
    )

    @model_validator(mode="after")
    def validate_classifications(self):
        if DataClassification.UNKNOWN in self.allowed_classifications:
            raise ValueError("Unknown data classification cannot be approved")
        if len(set(self.allowed_classifications)) != len(
            self.allowed_classifications
        ):
            raise ValueError("Duplicate data classifications")
        return self


class ProviderRegistry(BaseModel):
    """Trusted, explicitly supplied approvals. Defaults to deny all providers."""

    model_config = ConfigDict(
        extra="forbid", strict=True, frozen=True, revalidate_instances="always"
    )

    approvals: tuple[ProviderApproval, ...] = ()

    @model_validator(mode="after")
    def validate_unique_pairs(self):
        pairs = [
            (item.provider_id, item.model_id)
            for item in self.approvals
        ]
        if len(pairs) != len(set(pairs)):
            raise ValueError("Duplicate provider/model approval")
        return self

    def require_approval(
        self,
        *,
        provider_id: str,
        model_id: str,
        classification: DataClassification,
    ) -> ProviderApproval:
        """Return the exact enabled approval or raise a sanitized denial."""
        approval = next(
            (
                item
                for item in self.approvals
                if item.provider_id == provider_id and item.model_id == model_id
            ),
            None,
        )
        if (
            approval is None
            or not approval.enabled
            or classification not in approval.allowed_classifications
        ):
            raise ProviderApprovalDenied(
                "External provider/model is not approved for this data"
            )
        return approval


class ProviderApprovalDenied(PermissionError):
    """Sanitized failure to match a trusted provider approval."""


def authorize_external_provider(
    *,
    processing_request: ProcessingRequest,
    journal_config: JournalConfig,
    registry: ProviderRegistry,
    provider_id: str,
    model_id: str,
) -> ProviderApproval:
    """Recheck journal policy and exact trusted provider approval at call time.

    ProcessingRequest.provider_approved is retained as an additional
    caller-supplied policy gate; it is never sufficient without this registry.
    """
    try:
        decision: PolicyDecision = require_authorization(
            processing_request, journal_config
        )
    except PrivacyPolicyError:
        raise ProviderApprovalDenied(
            "External processing authorization denied"
        ) from None

    if (
        not decision.authorized
        or decision.mode != ProcessingMode.API
        or not decision.external_transfer_allowed
        or decision.classification != processing_request.classification
    ):
        raise ProviderApprovalDenied(
            "External processing authorization denied"
        )

    return registry.require_approval(
        provider_id=provider_id,
        model_id=model_id,
        classification=decision.classification,
    )
