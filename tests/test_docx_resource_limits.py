"""Resource-limit regression tests for untrusted synthetic DOCX input."""

from io import BytesIO
from unittest.mock import Mock
from zipfile import ZIP_BZIP2, ZIP_DEFLATED, ZipFile

import pytest
from docx import Document

from src.editorial_pipeline.privacy_models import ProcessingRequest
from src.editorial_pipeline.screening_models import JournalConfig
from src.editorial_pipeline.secure_pipeline import PipelineStatus, SecurePipeline
from src.ingestion import docx_parser_v2 as parser


@pytest.fixture
def synthetic_docx(tmp_path):
    path = tmp_path / "synthetic.docx"
    doc = Document()
    doc.add_heading("Synthetic manuscript", level=0)
    doc.add_heading("Abstract", level=1)
    doc.add_paragraph("Synthetic abstract.")
    doc.save(path)
    return path


@pytest.mark.parametrize(
    ("limit_name", "limit", "message"),
    [
        ("MAX_DOCX_FILE_BYTES", 1, "file size limit"),
        ("MAX_DOCX_MEMBERS", 1, "member count limit"),
        ("MAX_DOCX_MEMBER_BYTES", 1, "member size limit"),
        ("MAX_DOCX_TOTAL_UNCOMPRESSED_BYTES", 1, "total uncompressed size limit"),
    ],
)
def test_limits_reject_before_document_parser(
    synthetic_docx, monkeypatch, limit_name, limit, message
):
    monkeypatch.setattr(parser, limit_name, limit)
    document = Mock()
    monkeypatch.setattr(parser, "Document", document)

    with pytest.raises(parser.DocumentParsingError, match=message):
        parser.extract_manuscript(synthetic_docx)

    document.assert_not_called()


def test_exact_limits_allow_valid_docx(synthetic_docx, monkeypatch):
    with ZipFile(synthetic_docx) as archive:
        sizes = [item.file_size for item in archive.infolist()]
    monkeypatch.setattr(parser, "MAX_DOCX_FILE_BYTES", synthetic_docx.stat().st_size)
    monkeypatch.setattr(parser, "MAX_DOCX_MEMBERS", len(sizes))
    monkeypatch.setattr(parser, "MAX_DOCX_MEMBER_BYTES", max(sizes))
    monkeypatch.setattr(parser, "MAX_DOCX_TOTAL_UNCOMPRESSED_BYTES", sum(sizes))

    assert parser.extract_manuscript(synthetic_docx).abstract == "Synthetic abstract."


def test_compressed_payload_limit(tmp_path, monkeypatch):
    path = tmp_path / "compressed.docx"
    with ZipFile(path, "w", compression=ZIP_DEFLATED) as archive:
        archive.writestr("word/document.xml", b"A" * 8192)

    monkeypatch.setattr(parser, "MAX_DOCX_MEMBER_BYTES", 4096)
    document = Mock()
    monkeypatch.setattr(parser, "Document", document)
    with pytest.raises(parser.DocumentParsingError, match="member size limit"):
        parser.extract_manuscript(path)
    document.assert_not_called()


def test_duplicate_archive_members_rejected(tmp_path, monkeypatch):
    path = tmp_path / "duplicate.docx"
    with ZipFile(path, "w") as archive:
        archive.writestr("word/document.xml", b"first")
        with pytest.warns(UserWarning, match="Duplicate name"):
            archive.writestr("word/document.xml", b"second")

    document = Mock()
    monkeypatch.setattr(parser, "Document", document)
    with pytest.raises(parser.DocumentParsingError, match="duplicate members"):
        parser.extract_manuscript(path)
    document.assert_not_called()


def test_unsupported_compression_rejected(tmp_path, monkeypatch):
    path = tmp_path / "unsupported.docx"
    with ZipFile(path, "w", compression=ZIP_BZIP2) as archive:
        archive.writestr("word/document.xml", b"synthetic")

    document = Mock()
    monkeypatch.setattr(parser, "Document", document)
    with pytest.raises(
        parser.DocumentParsingError, match="Unsupported DOCX archive compression"
    ):
        parser.extract_manuscript(path)
    document.assert_not_called()


def test_parser_receives_validated_snapshot(synthetic_docx, monkeypatch):
    original_bytes = synthetic_docx.read_bytes()

    def parse_snapshot(stream):
        assert isinstance(stream, BytesIO)
        assert stream.tell() == 0
        assert stream.getvalue() == original_bytes
        synthetic_docx.write_bytes(b"changed after validation")
        return Document(stream)

    monkeypatch.setattr(parser, "Document", parse_snapshot)
    assert parser.extract_manuscript(synthetic_docx).abstract == "Synthetic abstract."


def test_resource_rejection_is_sanitized_in_secure_pipeline(
    synthetic_docx, monkeypatch, caplog
):
    monkeypatch.setattr(parser, "MAX_DOCX_FILE_BYTES", 1)
    result = SecurePipeline().run(
        synthetic_docx,
        ProcessingRequest(classification="synthetic"),
        JournalConfig(journal_name="Synthetic journal"),
    )

    assert result.status == PipelineStatus.FAILED
    assert result.manuscript is None
    assert result.errors == ["Document ingestion failed"]
    assert str(synthetic_docx) not in caplog.text
