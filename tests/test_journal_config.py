import json
from unittest.mock import Mock

import pytest
from pydantic import ValidationError

from examples import demo_deterministic
from main_editorial import main
from src.editorial_pipeline.journal_config import (
    DEFAULT_CONFIG_PATH,
    load_journal_config,
)
from src.editorial_pipeline.privacy_models import ProcessingRequest
from src.editorial_pipeline.privacy_policy import evaluate_policy
from src.editorial_pipeline.screening_models import JournalConfig
from src.editorial_pipeline.secure_pipeline import PipelineStatus, SecurePipeline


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
    assert config.required_sections == (
        "introduction",
        "methods",
        "results",
        "discussion",
        "conclusion",
        "funding",
        "conflicts_of_interest",
    )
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
    path.write_text(
        json.dumps({"journal_name": "Test", "min_keywords": 6, "max_keywords": 3}),
        encoding="utf-8",
    )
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
    assert (
        main(
            [
                "--path",
                "synthetic.docx",
                "--classification",
                "synthetic",
                "--config",
                str(path),
            ]
        )
        == 1
    )
    run.assert_not_called()


@pytest.mark.parametrize("field", ["local_ai_allowed", "external_ai_allowed"])
@pytest.mark.parametrize("value", ["true", "false", 1, 0, None, 1.0])
def test_ai_permissions_require_actual_booleans(field, value):
    with pytest.raises(ValidationError):
        JournalConfig(journal_name="Synthetic journal", **{field: value})


@pytest.mark.parametrize(
    "field", ["abstract_required", "keywords_required", "unique_keywords_required"]
)
def test_metadata_flags_are_strict(field):
    with pytest.raises(ValidationError):
        JournalConfig(journal_name="Synthetic journal", **{field: "true"})


@pytest.mark.parametrize(
    "field",
    [
        "min_abstract_words",
        "max_abstract_words",
        "min_keywords",
        "max_keywords",
        "max_title_words",
    ],
)
@pytest.mark.parametrize("value", ["3", 3.0, True])
def test_numeric_limits_are_strict(field, value):
    with pytest.raises(ValidationError):
        JournalConfig(journal_name="Synthetic journal", **{field: value})


def test_unknown_configuration_field_rejected():
    with pytest.raises(ValidationError):
        JournalConfig(journal_name="Synthetic journal", external_ai_allow=True)


@pytest.mark.parametrize("field", ["local_ai_allowed", "external_ai_allowed"])
def test_permissions_cannot_be_modified(field):
    config = JournalConfig(journal_name="Synthetic journal")
    with pytest.raises(ValidationError):
        setattr(config, field, True)
    assert getattr(config, field) is False


def test_section_and_scope_collections_are_immutable():
    sections = ["methods"]
    keywords = ["analytical chemistry"]
    config = JournalConfig(
        journal_name="Synthetic journal",
        required_sections=sections,
        scope_keywords=keywords,
    )
    sections.append("results")
    keywords.append("statistics")
    assert config.required_sections == ("methods",)
    assert config.scope_keywords == ("analytical chemistry",)
    with pytest.raises(ValidationError):
        config.required_sections += ("results",)


@pytest.mark.parametrize(
    "field,mode",
    [
        ("local_ai_allowed", "local"),
        ("external_ai_allowed", "api"),
    ],
)
def test_policy_revalidates_unsafe_model_copy(field, mode):
    config = JournalConfig(journal_name="Synthetic journal").model_copy(
        update={field: "true"}
    )
    request = ProcessingRequest(
        classification="synthetic", mode=mode, provider_approved=True
    )
    with pytest.raises(ValidationError):
        evaluate_policy(request, config)


def test_invalid_config_fails_closed_before_parser(monkeypatch):
    config = JournalConfig(journal_name="Synthetic journal").model_copy(
        update={"external_ai_allowed": "true"}
    )
    parser = Mock()
    monkeypatch.setattr(
        "src.editorial_pipeline.secure_pipeline.extract_manuscript", parser
    )
    result = SecurePipeline().run(
        "synthetic.docx",
        ProcessingRequest(
            classification="synthetic", mode="api", provider_approved=True
        ),
        config,
    )
    assert result.status == PipelineStatus.FAILED
    assert result.manuscript is None
    assert result.errors == ["Authorization evaluation failed"]
    parser.assert_not_called()


def test_json_profile_rejects_non_boolean_permission(tmp_path):
    path = tmp_path / "invalid.json"
    path.write_text(
        json.dumps(
            {"journal_name": "Synthetic journal", "external_ai_allowed": "true"}
        ),
        encoding="utf-8",
    )
    with pytest.raises(ValidationError):
        load_journal_config(path)
