"""Figure caption punctuation and parent-level panel references."""

import pytest
from docx import Document

from src.editorial_pipeline.journal_config import load_journal_config
from src.editorial_pipeline.screening.consistency import check_consistency
from src.editorial_pipeline.screening_models import BlockType
from src.ingestion.block_classifier import classify_paragraph
from src.ingestion.docx_parser_v2 import extract_manuscript


def screen(doc, tmp_path):
    path = tmp_path / "synthetic.docx"
    doc.save(path)
    m = extract_manuscript(path)
    return m, check_consistency(m, load_journal_config()).findings


def test_numbered_captions_and_panel_callout(tmp_path):
    doc = Document()
    doc.add_heading("Results", 1)
    doc.add_paragraph("See Figures 1-13 and Figure 15.")
    doc.add_paragraph("The plot (Fig. 14A and B) shows two groups.")
    for n in range(1, 16):
        label = "Figure." if n == 12 else "Figure"
        doc.add_heading(f"{label} {n}. Synthetic data.", 3)
    m, findings = screen(doc, tmp_path)
    assert not findings, [f.finding_id for f in findings]
    captions = [b for b in m.text_blocks if b.block_type == BlockType.FIGURE_CAPTION]
    assert len(captions) == 15
    assert captions[11].text == "Figure. 12. Synthetic data."
    assert "Fig. 14A and B" in m.full_text


@pytest.mark.parametrize(
    "callout, expected",
    [
        ("Fig. 14A and B", [14]),
        ("Figure 14b", [14]),
        ("Figs. 14A, 14B and 15C", [14, 15]),
        ("Figures 1–3 and 4A", [1, 2, 3, 4]),
        ("Figure 14AB", []),
        ("Fig. 14A2", []),
        ("Figure 14.5", []),
        ("Fig. 1001A", []),
        ("Table 14A", []),
        ("Figure S14A", []),
    ],
)
def test_parent_number_and_evidence(tmp_path, callout, expected):
    doc = Document()
    doc.add_heading("Results", 1)
    source = f"See {callout}."
    doc.add_paragraph(source)
    _, findings = screen(doc, tmp_path)
    assert [f.finding_id for f in findings] == [f"CONS-006-{n}" for n in expected]
    assert all(f.evidence[0].quote == source for f in findings)


@pytest.mark.parametrize(
    "text", ["Figure. 12 shows data.", "Figure. 12.5", "Figure.. 12. Data"]
)
def test_dotted_label_does_not_make_prose_a_caption(text):
    assert classify_paragraph(text) == BlockType.PARAGRAPH
