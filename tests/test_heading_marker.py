import pytest
from docx import Document

from src.ingestion.docx_parser_v2 import extract_manuscript, recognize_section


@pytest.mark.parametrize("style", ["Normal", "Heading 1"])
def test_marked_conclusions_keep_original_evidence(tmp_path, style):
    doc = Document()
    doc.add_heading("Synthetic paper", level=0)
    heading = "{P1} Conclusions"
    doc.add_paragraph(heading, style=style)
    doc.add_paragraph("Synthetic conclusion.")
    doc.add_paragraph("Funding")
    doc.add_paragraph("None.")
    path = tmp_path / "marked.docx"
    doc.save(path)
    manuscript = extract_manuscript(path)
    assert manuscript.sections["conclusion"] == "Synthetic conclusion."
    assert any(
        block.text == heading and block.section == "conclusion"
        for block in manuscript.text_blocks
    )
    assert manuscript.sections["funding"] == "None."


@pytest.mark.parametrize(
    "text",
    [
        "{P1} Conclusions remain uncertain.",
        "{P1} Unknown section",
        "{P1}Conclusions",
        "{P2} Conclusions",
        "See {P1} Conclusions",
    ],
)
def test_marker_does_not_promote_unrelated_text(text):
    assert recognize_section(text) is None


def test_marked_numbered_heading():
    assert recognize_section("{P1}\u00a05. Conclusions:") == "conclusion"
