"""Administrative declarations in synthetic DOCX paragraphs."""

import pytest
from docx import Document

from src.editorial_pipeline.journal_config import load_journal_config
from src.editorial_pipeline.screening.completeness import check_completeness
from src.editorial_pipeline.screening.context_builder import build_methodology_context
from src.ingestion.docx_parser_v2 import extract_manuscript

DECLARATIONS = [
    ("Acknowledgments", "acknowledgments", "Thanks to the reviewers."),
    ("Author Contributions", "author_contributions", "Design: A.B."),
    ("Funding", "funding", "No external funding."),
    ("Institutional Review Board Statement", "ethics", "Approval waived."),
    ("Informed Consent Statement", "ethics", "Not applicable."),
    ("Data Availability Statement", "data_availability", "Available on request."),
    ("Conflicts of Interest", "conflicts_of_interest", "None declared."),
]


def parse(doc, tmp_path):
    path = tmp_path / "synthetic.docx"
    doc.save(path)
    return extract_manuscript(path)


@pytest.mark.parametrize("style", ["Normal", "Heading 1"])
def test_declarations_in_order(tmp_path, style):
    doc = Document()
    doc.add_heading("Synthetic paper", level=0)
    doc.add_paragraph("Abstract: A synthetic study.")
    doc.add_heading("Conclusions", level=1)
    doc.add_paragraph("Scientific content.")
    for label, _, value in DECLARATIONS:
        p = doc.add_paragraph(style=style)
        p.add_run(label + ":").bold = True
        p.add_run("\u00a0" + value)
    doc.add_heading("References", level=1)
    doc.add_paragraph("Sample citation.")
    m = parse(doc, tmp_path)
    for label, section, value in DECLARATIONS:
        assert value in m.sections[section].splitlines()
        assert any(
            b.section == section and b.text == f"{label}:\u00a0{value}"
            for b in m.text_blocks
        )
    assert m.sections["ethics"] == "Approval waived.\nNot applicable."
    assert m.sections["references"] == "Sample citation."
    assert m.sections["conclusion"] == "Scientific content."
    assert not m.extraction_warnings
    context = build_methodology_context(m)
    assert any(b.text == "Scientific content." for b in context.blocks)
    assert all(b.section in {"abstract", "conclusion"} for b in context.blocks)
    result = check_completeness(m, load_journal_config())
    assert not any(
        f.finding_id in {"COMP-006-FUNDING", "COMP-006-CONFLICTS_OF_INTEREST"}
        for f in result.findings
    )


@pytest.mark.parametrize("label", ["FUNDING", "Funding ", "Funding\u00a0"])
def test_spacing_and_case(tmp_path, label):
    doc = Document()
    doc.add_heading("Conclusion", level=1)
    doc.add_paragraph(label + ":\tGrant: A1.")
    assert parse(doc, tmp_path).sections["funding"] == "Grant: A1."


@pytest.mark.parametrize(
    "text",
    [
        "We report Funding: none.",
        "Funding sources: unspecified.",
        "1. Funding: a bibliographic title.",
        "Funding:: none.",
        "Funding was received from a grant.",
    ],
)
def test_unrelated_text(tmp_path, text):
    doc = Document()
    doc.add_heading("Discussion", level=1)
    doc.add_paragraph(text)
    m = parse(doc, tmp_path)
    assert "funding" not in m.sections
    assert m.sections["discussion"] == text


@pytest.mark.parametrize("heading", ["References", "Supplementary Materials"])
def test_excluded_sections_do_not_satisfy_requirements(tmp_path, heading):
    doc = Document()
    doc.add_heading(heading, level=1)
    doc.add_paragraph("Funding: a synthetic citation.")
    assert "funding" not in parse(doc, tmp_path).sections


def test_standalone_label_still_accepts_following_paragraph(tmp_path):
    doc = Document()
    doc.add_paragraph("Funding:")
    doc.add_paragraph("No grant.")
    assert parse(doc, tmp_path).sections["funding"] == "No grant."


def test_declaration_does_not_consume_adjacent_text(tmp_path):
    doc = Document()
    doc.add_heading("Methods", level=1)
    doc.add_paragraph("Funding: Sample grant.")
    doc.add_paragraph("Samples were measured.")
    m = parse(doc, tmp_path)
    assert m.sections["methods"] == "Samples were measured."
    assert m.sections["funding"] == "Sample grant."
    assert all(
        "Sample grant" not in b.text for b in build_methodology_context(m).blocks
    )
