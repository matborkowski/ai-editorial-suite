from enum import Enum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class DataClassification(str, Enum):
    SYNTHETIC = "synthetic"
    PUBLIC = "public"
    CONFIDENTIAL = "confidential"
    UNKNOWN = "unknown"


class ProcessingMode(str, Enum):
    DEMO = "demo"
    LOCAL = "local"
    API = "api"


class PolicyViolation(str, Enum):
    UNKNOWN_CLASSIFICATION = "unknown_classification"
    CONFIDENTIAL_DEMO = "confidential_demo"
    PROCESSING_NOT_AUTHORIZED = "processing_not_authorized"
    LOCAL_AI_NOT_ALLOWED = "local_ai_not_allowed"
    EXTERNAL_AI_NOT_ALLOWED = "external_ai_not_allowed"
    PROVIDER_NOT_APPROVED = "provider_not_approved"


class ProcessingRequest(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        frozen=True,
        revalidate_instances="always",
    )

    classification: DataClassification = DataClassification.UNKNOWN
    mode: ProcessingMode = ProcessingMode.DEMO

    processing_authorized: bool = Field(
        default=False,
        strict=True,
    )

    provider_approved: bool = Field(
        default=False,
        strict=True,
    )


class PolicyDecision(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        frozen=True,
    )

    authorized: bool
    mode: ProcessingMode
    classification: DataClassification

    violations: tuple[PolicyViolation, ...] = ()

    external_transfer_allowed: bool = False

    human_authorization_required: Literal[True] = True
