"""Synthetic DOCX cases for letter-spaced captions."""

import pytest
from docx import Document

from src.editorial_pipeline.journal_config import load_journal_config
from src.editorial_pipeline.screening.consistency import check_consistency
from src.editorial_pipeline.screening_models import BlockType
from src.ingestion.block_classifier import classify_paragraph
from src.ingestion.docx_parser_v2 import extract_manuscript


@pytest.mark.parametrize(
    "label, word, kind, rule",
    [
        ("T a b l e", "Table", BlockType.TABLE_CAPTION, "CONS-007-1"),
        ("F I G U R E", "Figure", BlockType.FIGURE_CAPTION, "CONS-008-1"),
    ],
)
@pytest.mark.parametrize("referenced", [True, False])
def test_spaced_caption_and_evidence(tmp_path, label, word, kind, rule, referenced):
    doc = Document()
    doc.add_heading("Synthetic article", level=0)
    doc.add_heading("Introduction", level=1)
    reference = f"{word} 1 presents examples of synthetic data."
    if referenced:
        doc.add_paragraph(reference)
    caption = doc.add_paragraph()
    caption.add_run(f"{label} 1. ").bold = True
    caption.add_run("Example data")
    if word == "Table":
        doc.add_table(rows=1, cols=1).cell(0, 0).text = "Value"
    path = tmp_path / "example.docx"
    doc.save(path)
    manuscript = extract_manuscript(path)
    blocks = [b for b in manuscript.text_blocks if b.block_type == kind]
    assert [b.text for b in blocks] == [caption.text]
    assert classify_paragraph(reference) == BlockType.PARAGRAPH
    result = check_consistency(manuscript, load_journal_config())
    if referenced:
        assert not result.findings
    else:
        assert [f.finding_id for f in result.findings] == [rule]
        assert result.findings[0].evidence[0].quote == caption.text


@pytest.mark.parametrize("space", ["  ", "\u00a0", "\u202f"])
def test_spaced_caption_variants(space):
    label = space.join("TABLE")
    assert classify_paragraph(f"{label} 12: Data") == BlockType.TABLE_CAPTION
    assert classify_paragraph(f"{label} 12", "Caption") == BlockType.TABLE_CAPTION


@pytest.mark.parametrize(
    "text",
    [
        "T a b l e 1 presents data.",
        "T a b l e 1.5",
        "T a b l e 0. Data",
        "Tab le 1. Data",
    ],
)
def test_not_a_caption(text):
    assert classify_paragraph(text) == BlockType.PARAGRAPH
