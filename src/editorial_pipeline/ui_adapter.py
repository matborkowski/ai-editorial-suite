"""Local synthetic-only UI boundary; never return the internal report."""

from pathlib import Path
from tempfile import TemporaryDirectory

from src.editorial_pipeline.journal_config import PROFILE_PATHS, load_journal_config
from src.editorial_pipeline.privacy_models import ProcessingRequest
from src.editorial_pipeline.privacy_policy import require_authorization
from src.editorial_pipeline.screening_pipeline import (
    ScreeningPipeline,
    ScreeningSummary,
)
from src.editorial_pipeline.secure_pipeline import PipelineStatus
from src.ingestion.docx_parser_v2 import MAX_DOCX_FILE_BYTES


class DemoInputError(ValueError):
    """Invalid or unconfirmed demo input."""


class DemoScreeningError(RuntimeError):
    """Screening did not complete successfully."""


def screen_synthetic_upload(
    payload: bytes, *, confirmed: bool, profile: str = "research_article"
) -> ScreeningSummary:
    if confirmed is not True:
        raise DemoInputError("Confirm that the document is entirely synthetic.")
    if not isinstance(payload, bytes) or not 0 < len(payload) <= MAX_DOCX_FILE_BYTES:
        raise DemoInputError("Invalid document size or input.")

    config = load_journal_config(PROFILE_PATHS[profile])
    request = ProcessingRequest(classification="synthetic", mode="demo")
    require_authorization(request, config)

    # Ignore the supplied filename; the only path is private and fixed.
    with TemporaryDirectory(prefix="editorial_ui_") as directory:
        path = Path(directory) / "manuscript.docx"
        path.write_bytes(payload)
        result = ScreeningPipeline().run(path, request, config)
        if result.status != PipelineStatus.COMPLETED or result.report is None:
            raise DemoScreeningError("Screening did not complete.")
        return result.to_summary()
