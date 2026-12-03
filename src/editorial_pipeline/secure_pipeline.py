
import logging
from enum import Enum
from pathlib import Path
from uuid import uuid4

from pydantic import BaseModel, Field

from src.editorial_pipeline.screening_models import (
    JournalConfig,
    ManuscriptData,
)

from src.editorial_pipeline.privacy_models import (
    ProcessingRequest,
    PolicyDecision,
)

from src.editorial_pipeline.privacy_policy import (
    PrivacyPolicyError,
    require_authorization,
)

from src.ingestion.docx_parser_v2 import (
    extract_manuscript,
)


log = logging.getLogger(__name__)


class PipelineStatus(str, Enum):
    COMPLETED = "completed"
    DENIED = "denied"
    FAILED = "failed"


class PipelineResult(BaseModel):
    run_id: str = Field(min_length=1)

    status: PipelineStatus

    policy_decision: PolicyDecision | None = None

    # Keep extracted manuscript available to internal processing only.
    manuscript: ManuscriptData | None = Field(default=None, exclude=True, repr=False)

    errors: list[str] = Field(default_factory=list)


class SecurePipeline:
    """
    Authorization-controlled manuscript ingestion.

    External AI calls are not implemented.
    """

    def run(
        self,
        manuscript_path: str | Path,
        request: ProcessingRequest,
        config: JournalConfig,
    ) -> PipelineResult:

        run_id = str(uuid4())

        log.info(
            "Pipeline started: run_id=%s",
            run_id,
        )

        # --- MANDATORY AUTHORIZATION ---

        try:
            decision = require_authorization(
                request,
                config,
            )

        except PrivacyPolicyError as exc:

            log.warning(
                "Pipeline denied: run_id=%s",
                run_id,
            )

            return PipelineResult(
                run_id=run_id,
                status=PipelineStatus.DENIED,
                policy_decision=exc.decision,
                errors=["Processing authorization denied"],
            )

        except Exception:

            log.error(
                "Authorization evaluation failed: run_id=%s",
                run_id,
            )

            return PipelineResult(
                run_id=run_id,
                status=PipelineStatus.FAILED,
                errors=["Authorization evaluation failed"],
            )

        # --- AUTHORIZED DOCUMENT INGESTION ---

        try:
            manuscript = extract_manuscript(
                manuscript_path
            )

        except Exception:

            log.error(
                "Document ingestion failed: run_id=%s",
                run_id,
            )

            return PipelineResult(
                run_id=run_id,
                status=PipelineStatus.FAILED,
                policy_decision=decision,
                errors=["Document ingestion failed"],
            )

        # --- EMPTY DOCUMENT VALIDATION ---

        if not manuscript.text_blocks:

            log.warning(
                "No extractable content: run_id=%s",
                run_id,
            )

            return PipelineResult(
                run_id=run_id,
                status=PipelineStatus.FAILED,
                policy_decision=decision,
                errors=["No extractable manuscript content"],
            )

        # --- SUCCESSFUL PROCESSING ---

        log.info(
            "Pipeline completed: run_id=%s",
            run_id,
        )

        return PipelineResult(
            run_id=run_id,
            status=PipelineStatus.COMPLETED,
            policy_decision=decision,
            manuscript=manuscript,
        )
