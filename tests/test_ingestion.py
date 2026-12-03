import json

import pytest
from docx import Document

from main_editorial import main


@pytest.fixture
def document_path(tmp_path):
    path = tmp_path / "synthetic.docx"
    doc = Document()
    doc.add_heading("Synthetic study", 0)
    doc.add_heading("Abstract", 1)
    doc.add_paragraph("Synthetic test content.")
    doc.save(path)
    return path


def test_cli_synthetic_demo(document_path, capsys):
    assert main(["--path", str(document_path), "--classification", "synthetic"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["status"] == "completed"
    assert report["human_verification_required"] is True
    assert report["assessment_statuses"]["methodology"] == "not_assessed"


@pytest.mark.parametrize(
    "args",
    [
        [],
        ["--classification", "confidential", "--authorized"],
        ["--classification", "public"],
    ],
)
def test_cli_denies_unauthorized_documents(args, monkeypatch, capsys):
    from unittest.mock import Mock

    extract = Mock(side_effect=AssertionError("Parser must not run"))
    monkeypatch.setattr(
        "src.editorial_pipeline.secure_pipeline.extract_manuscript", extract
    )
    assert main(["--path", "private.docx", *args]) == 2
    extract.assert_not_called()
    assert "private.docx" not in capsys.readouterr().out


def test_cli_public_authorized_demo(document_path):
    assert (
        main(
            ["--path", str(document_path), "--classification", "public", "--authorized"]
        )
        == 0
    )
