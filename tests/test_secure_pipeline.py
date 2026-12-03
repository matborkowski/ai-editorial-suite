import logging
from unittest.mock import Mock

import pytest
from docx import Document

from src.editorial_pipeline.privacy_models import (
    ProcessingRequest,
)
from src.editorial_pipeline.screening_models import (
    JournalConfig,
    ManuscriptData,
    TextBlock,
)
from src.editorial_pipeline.secure_pipeline import (
    PipelineStatus,
    SecurePipeline,
)

PARSER_PATH = "src.editorial_pipeline.secure_pipeline.extract_manuscript"


@pytest.fixture
def journal_config():
    return JournalConfig(
        journal_name="Test Journal",
    )


@pytest.fixture
def demo_request():
    return ProcessingRequest(
        classification="synthetic",
        mode="demo",
    )


@pytest.fixture
def synthetic_docx(tmp_path):

    path = tmp_path / "synthetic.docx"

    doc = Document()

    doc.add_heading(
        "Synthetic analytical study",
        level=0,
    )

    doc.add_heading("Abstract", level=1)

    doc.add_paragraph("This study evaluates an analytical method.")

    doc.add_heading("Materials and Methods", level=1)

    doc.add_paragraph("An ICP-MS instrument was used.")

    doc.save(path)

    return path


# --- AUTHORIZED PROCESSING ---


def test_authorized_demo_pipeline(
    synthetic_docx,
    demo_request,
    journal_config,
):

    result = SecurePipeline().run(
        synthetic_docx,
        demo_request,
        journal_config,
    )

    assert result.status == PipelineStatus.COMPLETED
    assert result.manuscript is not None

    assert result.manuscript.title == ("Synthetic analytical study")

    assert result.policy_decision.authorized is True
    assert result.errors == []


def test_unique_pipeline_run_ids(
    synthetic_docx,
    demo_request,
    journal_config,
):

    pipeline = SecurePipeline()

    first = pipeline.run(
        synthetic_docx,
        demo_request,
        journal_config,
    )

    second = pipeline.run(
        synthetic_docx,
        demo_request,
        journal_config,
    )

    assert first.run_id != second.run_id


# --- DENIED PROCESSING ---


@pytest.mark.parametrize(
    "classification, mode",
    [
        ("unknown", "demo"),
        ("unknown", "local"),
        ("unknown", "api"),
        ("confidential", "demo"),
        ("confidential", "local"),
        ("confidential", "api"),
        ("public", "demo"),
        ("public", "local"),
        ("public", "api"),
        ("synthetic", "local"),
        ("synthetic", "api"),
    ],
)
def test_denied_requests_do_not_call_parser(
    monkeypatch,
    journal_config,
    classification,
    mode,
):

    parser = Mock()

    monkeypatch.setattr(
        PARSER_PATH,
        parser,
    )

    request = ProcessingRequest(
        classification=classification,
        mode=mode,
    )

    result = SecurePipeline().run(
        "unread_document.docx",
        request,
        journal_config,
    )

    assert result.status == PipelineStatus.DENIED
    assert result.manuscript is None

    assert result.policy_decision.authorized is False

    parser.assert_not_called()


def test_authorization_failure_is_fail_closed(
    monkeypatch,
    demo_request,
    journal_config,
):

    parser = Mock()

    authorization = Mock(side_effect=RuntimeError("Unexpected authorization error"))

    monkeypatch.setattr(
        PARSER_PATH,
        parser,
    )

    monkeypatch.setattr(
        "src.editorial_pipeline.secure_pipeline.require_authorization",
        authorization,
    )

    result = SecurePipeline().run(
        "unread_document.docx",
        demo_request,
        journal_config,
    )

    assert result.status == PipelineStatus.FAILED
    assert result.manuscript is None

    parser.assert_not_called()


# --- AUTHORIZED PARSER EXECUTION ---


def test_authorized_request_calls_parser(
    monkeypatch,
    demo_request,
    journal_config,
):

    manuscript = ManuscriptData(
        manuscript_id="MS-001",
        title="Synthetic manuscript",
        text_blocks=[
            TextBlock(
                block_id="BLOCK-001",
                text="Synthetic text",
            )
        ],
    )

    parser = Mock(return_value=manuscript)

    monkeypatch.setattr(
        PARSER_PATH,
        parser,
    )

    result = SecurePipeline().run(
        "synthetic.docx",
        demo_request,
        journal_config,
    )

    parser.assert_called_once_with("synthetic.docx")

    assert result.status == PipelineStatus.COMPLETED


# --- DOCUMENT PROCESSING ERRORS ---


def test_missing_document(
    tmp_path,
    demo_request,
    journal_config,
):

    result = SecurePipeline().run(
        tmp_path / "missing.docx",
        demo_request,
        journal_config,
    )

    assert result.status == PipelineStatus.FAILED
    assert result.manuscript is None

    assert result.errors == ["Document ingestion failed"]


def test_empty_document(
    tmp_path,
    demo_request,
    journal_config,
):

    path = tmp_path / "empty.docx"

    doc = Document()
    doc.save(path)

    result = SecurePipeline().run(
        path,
        demo_request,
        journal_config,
    )

    assert result.status == PipelineStatus.FAILED
    assert result.manuscript is None

    assert result.errors == ["No extractable manuscript content"]


def test_corrupted_document(
    tmp_path,
    demo_request,
    journal_config,
):

    path = tmp_path / "corrupted.docx"

    path.write_bytes(b"Invalid DOCX content")

    result = SecurePipeline().run(
        path,
        demo_request,
        journal_config,
    )

    assert result.status == PipelineStatus.FAILED
    assert result.manuscript is None


# --- SAFE LOGGING ---


def test_manuscript_content_not_logged(
    monkeypatch,
    caplog,
    demo_request,
    journal_config,
):

    secret_title = "CONFIDENTIAL_TITLE_MARKER"
    secret_text = "CONFIDENTIAL_CONTENT_MARKER"
    secret_path = "CONFIDENTIAL_PATH_MARKER.docx"

    manuscript = ManuscriptData(
        manuscript_id="MS-001",
        title=secret_title,
        text_blocks=[
            TextBlock(
                block_id="BLOCK-001",
                text=secret_text,
            )
        ],
    )

    parser = Mock(return_value=manuscript)

    monkeypatch.setattr(
        PARSER_PATH,
        parser,
    )

    with caplog.at_level(logging.INFO):
        result = SecurePipeline().run(
            secret_path,
            demo_request,
            journal_config,
        )

    assert result.status == PipelineStatus.COMPLETED

    assert secret_title not in caplog.text
    assert secret_text not in caplog.text
    assert secret_path not in caplog.text


def test_sensitive_exception_not_logged(
    monkeypatch,
    caplog,
    demo_request,
    journal_config,
):

    secret = "CONFIDENTIAL_EXCEPTION_MARKER"

    parser = Mock(side_effect=RuntimeError(secret))

    monkeypatch.setattr(
        PARSER_PATH,
        parser,
    )

    with caplog.at_level(logging.INFO):
        result = SecurePipeline().run(
            "synthetic.docx",
            demo_request,
            journal_config,
        )

    assert result.status == PipelineStatus.FAILED

    assert secret not in caplog.text
    assert secret not in str(result.errors)


def test_demo_mode_disallows_external_transfer(
    synthetic_docx,
    demo_request,
    journal_config,
):

    result = SecurePipeline().run(
        synthetic_docx,
        demo_request,
        journal_config,
    )

    assert result.status == PipelineStatus.COMPLETED

    assert result.policy_decision.external_transfer_allowed is False


@pytest.mark.parametrize(
    "updates",
    [
        {"processing_authorized": "false"},
        {"provider_approved": "false"},
        {"classification": "unrestricted"},
        {"mode": "unrestricted"},
    ],
)
def test_invalid_request_instance_fails_before_ingestion(monkeypatch, updates):
    parser = Mock()
    monkeypatch.setattr(PARSER_PATH, parser)
    request = ProcessingRequest(
        classification="public",
        mode="api",
        processing_authorized=True,
        provider_approved=True,
    ).model_copy(update=updates)
    config = JournalConfig(journal_name="Synthetic", external_ai_allowed=True)

    result = SecurePipeline().run("synthetic.docx", request, config)

    assert result.status == PipelineStatus.FAILED
    assert result.errors == ["Authorization evaluation failed"]
    assert result.manuscript is None
    assert result.policy_decision is None
    parser.assert_not_called()
