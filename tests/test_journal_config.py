import json
from unittest.mock import Mock

import pytest
from pydantic import ValidationError

from examples import demo_deterministic
from main_editorial import main
from src.editorial_pipeline.journal_config import DEFAULT_CONFIG_PATH, load_journal_config
from src.editorial_pipeline.screening_models import JournalConfig


def test_shared_profile_values():
    config = load_journal_config()
    assert config.journal_name == "Synthetic Journal of Analytical Science"
    assert config.manuscript_type == "research_article"
    assert config.language == "english"
    assert (config.min_abstract_words, config.max_abstract_words) == (100, 250)
    assert config.max_title_words == 12
    assert (config.min_keywords, config.max_keywords) == (3, 6)
    assert config.abstract_required and config.keywords_required
    assert config.unique_keywords_required
    assert config.required_sections == [
        "introduction", "methods", "results", "discussion", "conclusion",
        "funding", "conflicts_of_interest",
    ]
    assert not config.local_ai_allowed and not config.external_ai_allowed
    assert config.scope_description and config.scope_keywords


def test_default_config_is_independent_of_working_directory(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert DEFAULT_CONFIG_PATH.is_absolute()
    assert load_journal_config() == demo_deterministic.create_journal_config()


def test_demo_uses_shared_loader(monkeypatch):
    profile = JournalConfig(journal_name="Alternate synthetic profile")
    loader = Mock(return_value=profile)
    monkeypatch.setattr(demo_deterministic, "load_journal_config", loader)
    assert demo_deterministic.create_journal_config() is profile
    loader.assert_called_once_with()


def test_invalid_profile_rejected(tmp_path):
    path = tmp_path / "invalid.json"
    path.write_text(json.dumps({"journal_name": "Test", "min_keywords": 6, "max_keywords": 3}), encoding="utf-8")
    with pytest.raises(ValidationError):
        load_journal_config(path)


def test_cli_default_profile_matches_demo(tmp_path, capsys):
    path = tmp_path / "synthetic.docx"
    demo_deterministic.create_synthetic_manuscript(path)
    assert main(["--path", str(path), "--classification", "synthetic"]) == 0
    cli = json.loads(capsys.readouterr().out)
    assert demo_deterministic.main() == 0
    demo = capsys.readouterr().out
    assert cli["total_findings"] == 10
    assert "Total findings: 10" in demo
    assert "Journal: Synthetic Journal of Analytical Science" in demo


def test_cli_invalid_config_fails_before_ingestion(tmp_path, monkeypatch):
    path = tmp_path / "invalid.json"
    path.write_text("not JSON", encoding="utf-8")
    run = Mock()
    monkeypatch.setattr("main_editorial.ScreeningPipeline.run", run)
    assert main(["--path", "synthetic.docx", "--classification", "synthetic", "--config", str(path)]) == 1
    run.assert_not_called()
