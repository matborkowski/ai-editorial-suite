"""Synthetic DOCX regressions for keyword boundaries."""

import pytest
from docx import Document

from src.ingestion.docx_parser_v2 import extract_manuscript


@pytest.mark.parametrize("label", ["Keywords: ", "Key words: ", "Keywords\n"])
@pytest.mark.parametrize("bilingual", [False, True])
def test_keyword_boundary(tmp_path, label, bilingual):
    doc = Document()
    doc.add_heading("Synthetic article", level=0)
    doc.add_paragraph("Abstract: English summary.")
    values = "alpha; beta, gamma; pH 7.4, active film."
    for paragraph in (label + values).splitlines():
        doc.add_paragraph(paragraph)
    following = []
    if bilingual:
        following.extend(
            [
                "Przykładowy tytuł",
                "Streszczenie: Tekst, dalszy ciąg.",
                "Słowa kluczowe: próbka, analiza.",
            ]
        )
    following.append("Ordinary body text, with commas; and semicolons.")
    for paragraph in following:
        doc.add_paragraph(paragraph)
    doc.add_paragraph("Funding")
    doc.add_paragraph("None.")
    path = tmp_path / "synthetic.docx"
    doc.save(path)

    result = extract_manuscript(path)
    assert result.keywords == ["alpha", "beta", "gamma", "pH 7.4", "active film"]
    assert result.sections["keywords"] == values
    assert result.abstract == "English summary."
    assert result.sections["funding"] == "None."
    assert values in result.full_text
    for paragraph in following:
        assert paragraph in result.full_text
        assert any(
            block.text == paragraph and block.section is None
            for block in result.text_blocks
        )


def test_metadata_cannot_restart_after_keywords(tmp_path):
    doc = Document()
    doc.add_paragraph("Keywords: one; two.")
    doc.add_paragraph("Abstract: Another summary.")
    doc.add_paragraph("Keywords: three, four.")
    path = tmp_path / "metadata.docx"
    doc.save(path)

    result = extract_manuscript(path)
    assert result.keywords == ["one", "two"]
    assert not result.title
    assert not result.abstract
    assert "Keywords: three, four." in result.full_text


def test_multiline_list_ends_before_bilingual_metadata(tmp_path):
    doc = Document()
    doc.add_heading("Synthetic article", level=0)
    doc.add_heading("Keywords", level=1)
    doc.add_paragraph("alpha; pH 7.4")
    doc.add_paragraph("beta; alpha.")
    doc.add_paragraph("Drugi tytuł")
    doc.add_paragraph("Streszczenie: Opis, dalszy ciąg.")
    path = tmp_path / "multiline.docx"
    doc.save(path)

    result = extract_manuscript(path)
    assert result.keywords == ["alpha", "pH 7.4", "beta", "alpha"]
    assert result.sections["keywords"] == "alpha; pH 7.4\nbeta; alpha."
    assert "Drugi tytuł" in result.full_text
