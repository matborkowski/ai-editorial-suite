"""Load the shared journal profile for the MVP."""

from pathlib import Path

from src.editorial_pipeline.screening_models import JournalConfig

DEFAULT_CONFIG_PATH = Path(__file__).resolve().parent / "config" / "journal_config.json"


def load_journal_config(path: str | Path = DEFAULT_CONFIG_PATH) -> JournalConfig:
    return JournalConfig.model_validate_json(Path(path).read_text(encoding="utf-8-sig"))
