"""Regression cases for captions with inherited outline levels."""

import pytest
from docx import Document
from docx.enum.style import WD_STYLE_TYPE

from src.editorial_pipeline.journal_config import load_journal_config
from src.editorial_pipeline.screening.consistency import check_consistency
from src.editorial_pipeline.screening.context_builder import build_methodology_context
from src.editorial_pipeline.screening_models import BlockType
from src.ingestion.docx_parser_v2 import extract_manuscript


def parse(doc, tmp_path):
    path = tmp_path / "synthetic.docx"
    doc.save(path)
    return extract_manuscript(path)


def test_mixed_caption_styles(tmp_path):
    doc = Document()
    style = doc.styles.add_style("Press_2.3_heading3", WD_STYLE_TYPE.PARAGRAPH)
    style.base_style = doc.styles["Heading 3"]
    doc.add_heading("Results and Discussion", 1)
    doc.add_paragraph("See Figures 1-15.")
    for n in range(1, 16):
        doc.add_paragraph(f"Figure {n}. Example.", style=style if n > 8 else "Normal")
    doc.add_paragraph("Figure 10 presents the measurements.")
    m = parse(doc, tmp_path)
    assert sum(b.block_type == BlockType.FIGURE_CAPTION for b in m.text_blocks) == 15
    assert m.text_blocks[-1].block_type == BlockType.PARAGRAPH
    assert m.text_blocks[-1].section == "results_and_discussion"
    assert not check_consistency(m, load_journal_config()).findings


@pytest.mark.parametrize(
    "heading, section",
    [
        ("Methods", "methods"),
        ("Funding", "funding"),
        ("References", "references"),
        ("Supplementary Materials", "supplementary_materials"),
        ("Unknown branch", None),
    ],
)
@pytest.mark.parametrize(
    "label, kind",
    [
        ("Figure 9. Example.", BlockType.FIGURE_CAPTION),
        ("Table 4: Measurements", BlockType.TABLE_CAPTION),
    ],
)
def test_keep_section_and_evidence(tmp_path, heading, section, label, kind):
    doc = Document()
    doc.add_heading(heading, 1)
    doc.add_heading(label, 3)
    doc.add_paragraph("Following paragraph.")
    doc.add_heading("Conclusion", 1)
    m = parse(doc, tmp_path)
    caption = m.text_blocks[1]
    assert caption.block_type == kind
    assert caption.text == label and caption.paragraph == 2
    assert caption.section == m.text_blocks[2].section == section
    assert m.text_blocks[3].section == "conclusion"
    context = build_methodology_context(m)
    assert (caption.block_id in context.block_ids) == (section == "methods")


@pytest.mark.parametrize(
    "text", ["Figure 10 presents results.", "Figure 12", "Figure 9-12", "Figure 1.5"]
)
def test_ambiguous_heading_stays_heading(tmp_path, text):
    doc = Document()
    doc.add_heading("Results", 1)
    doc.add_heading(text, 3)
    assert parse(doc, tmp_path).text_blocks[1].block_type == BlockType.HEADING
