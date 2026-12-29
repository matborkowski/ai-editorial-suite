"""Title identification with custom Word paragraph styles."""

import pytest
from docx import Document
from docx.enum.style import WD_STYLE_TYPE

from src.editorial_pipeline.screening_models import BlockType
from src.ingestion.docx_parser_v2 import extract_manuscript


def parse_example(tmp_path, style_name, *, base="Normal", before=None, text="Study A"):
    doc = Document()
    style = doc.styles.add_style(style_name, WD_STYLE_TYPE.PARAGRAPH)
    style.base_style = doc.styles[base]
    if before:
        doc.add_paragraph(before)
    doc.add_paragraph(text, style=style)
    doc.add_paragraph("Abstract: Sample summary.")
    doc.add_heading("Introduction", level=1)
    doc.add_paragraph("Body text.")
    path = tmp_path / "synthetic.docx"
    doc.save(path)
    return extract_manuscript(path)


@pytest.mark.parametrize(
    "style_name",
    ["MDPI_1.2_title", "Press-2.4-Title", "Article Title", "Manuscript_Title"],
)
@pytest.mark.parametrize("base", ["Normal", "Heading 1"])
def test_custom_title_preserves_metadata(tmp_path, style_name, base):
    m = parse_example(tmp_path, style_name, base=base)
    assert m.title == "Study A"
    assert m.abstract == "Sample summary."
    assert m.sections["introduction"] == "Body text."
    assert m.text_blocks[0].block_type == BlockType.TITLE
    assert m.text_blocks[0].text == "Study A"
    assert not m.extraction_warnings


@pytest.mark.parametrize(
    "style_name",
    [
        "Running Title",
        "Journal_Title",
        "Section_Title",
        "Press_1.2_subtitle",
        "Table Title",
    ],
)
def test_non_article_styles_are_not_titles(tmp_path, style_name):
    assert not parse_example(tmp_path, style_name).title


@pytest.mark.parametrize(
    "text", ["Table 1. Data", "Figure 1. Data", "Methods", "Keywords: a; b"]
)
def test_structural_text_is_not_a_title(tmp_path, text):
    assert not parse_example(tmp_path, "Press_1.2_title", text=text).title


def test_body_title_style_cannot_set_document_title(tmp_path):
    assert not parse_example(tmp_path, "Press_1.2_title", before="Methods").title


def test_preserve_existing_title(tmp_path):
    m = parse_example(tmp_path, "Press_1.2_title", before="Original title")
    assert m.title == "Original title"
    assert sum(b.block_type == BlockType.TITLE for b in m.text_blocks) == 1
