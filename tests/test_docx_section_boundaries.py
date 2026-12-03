"""Regression tests for section boundaries and methodology data minimization."""

import pytest
from docx import Document
from docx.enum.style import WD_STYLE_TYPE
from docx.oxml import OxmlElement
from docx.oxml.ns import qn

from src.editorial_pipeline.screening.context_builder import build_methodology_context
from src.editorial_pipeline.screening_models import BlockType
from src.ingestion.docx_parser_v2 import extract_manuscript


def parse(doc, tmp_path):
    path = tmp_path / "synthetic.docx"
    doc.save(path)
    return extract_manuscript(path)


def with_title():
    doc = Document()
    doc.add_heading("Synthetic manuscript", level=0)
    return doc


def context_text(manuscript):
    return [block.text for block in build_methodology_context(manuscript).blocks]


@pytest.mark.parametrize("inline", [False, True])
def test_unknown_main_section_ends_keywords(inline, tmp_path):
    doc = with_title()
    if inline:
        doc.add_paragraph("Keywords: ICP-MS; palladium")
    else:
        doc.add_heading("Keywords", level=1)
        doc.add_paragraph("ICP-MS; palladium")
    doc.add_heading("Experimental design", level=1)
    doc.add_paragraph("Unclassified design text.")
    doc.add_heading("Methods", level=1)
    doc.add_paragraph("Known method text.")
    manuscript = parse(doc, tmp_path)
    assert manuscript.keywords == ["ICP-MS", "palladium"]
    assert manuscript.sections["keywords"] == "ICP-MS; palladium"
    assert manuscript.sections["methods"] == "Known method text."
    assert "Unclassified design text." in manuscript.full_text
    assert "Unclassified design text." not in context_text(manuscript)
    assert any(
        "Unrecognized or ambiguous section" in w for w in manuscript.extraction_warnings
    )


def test_unknown_main_section_excludes_its_table_and_descendants(tmp_path):
    doc = with_title()
    doc.add_heading("Methods", level=1)
    doc.add_paragraph("Known methods.")
    doc.add_heading("Other information", level=1)
    doc.add_paragraph("Excluded body.")
    table = doc.add_table(rows=1, cols=1)
    table.cell(0, 0).text = "Excluded table"
    doc.add_heading("Results", level=2)
    doc.add_paragraph("Excluded nested body.")
    doc.add_heading("Results", level=1)
    doc.add_paragraph("Known results.")
    manuscript = parse(doc, tmp_path)
    assert manuscript.sections["methods"] == "Known methods."
    assert manuscript.sections["results"] == "Known results."
    expected = {
        "Other information",
        "Excluded body.",
        "Excluded table",
        "Excluded nested body.",
    }
    for block in manuscript.text_blocks:
        if block.text in expected:
            assert block.section is None
    assert expected.isdisjoint(context_text(manuscript))
    assert "Known results." in context_text(manuscript)


def test_custom_subsections_and_return_to_parent(tmp_path):
    doc = with_title()
    doc.add_heading("Methods", level=1)
    doc.add_heading("Instrumentation", level=2)
    doc.add_heading("Settings", level=3)
    doc.add_paragraph("Instrument settings.")
    doc.add_heading("Funding", level=2)
    doc.add_paragraph("Excluded funding.")
    doc.add_heading("Validation", level=2)
    doc.add_paragraph("Validation parameters.")
    manuscript = parse(doc, tmp_path)
    assert "Instrumentation" in manuscript.sections["methods"]
    assert "Settings" in manuscript.sections["methods"]
    assert "Validation parameters." in manuscript.sections["methods"]
    assert manuscript.sections["funding"] == "Excluded funding."
    assert "Excluded funding." not in context_text(manuscript)
    assert "Validation parameters." in context_text(manuscript)


def test_structured_abstract_subheadings_do_not_create_body_sections(tmp_path):
    doc = with_title()
    doc.add_heading("Abstract", level=1)
    doc.add_heading("Methods", level=2)
    doc.add_paragraph("Abstract methods.")
    doc.add_heading("Results", level=2)
    doc.add_paragraph("Abstract results.")
    doc.add_heading("Introduction", level=1)
    doc.add_paragraph("Introduction body.")
    manuscript = parse(doc, tmp_path)
    assert "Abstract methods." in manuscript.abstract
    assert "Abstract results." in manuscript.abstract
    assert "methods" not in manuscript.sections
    assert "results" not in manuscript.sections
    assert manuscript.sections["introduction"] == "Introduction body."


def test_unknown_heading_before_title_is_not_mistaken_for_title(tmp_path):
    doc = Document()
    doc.add_heading("Other information", level=1)
    doc.add_paragraph("Unclassified text.")
    doc.add_heading("Methods", level=1)
    doc.add_paragraph("Known method.")
    manuscript = parse(doc, tmp_path)
    assert manuscript.title == ""
    assert manuscript.text_blocks[0].block_type == BlockType.HEADING
    assert manuscript.text_blocks[1].section is None
    assert manuscript.sections["methods"] == "Known method."


@pytest.mark.parametrize("style_based", [True, False])
def test_custom_outline_levels_are_respected(style_based, tmp_path):
    doc = with_title()
    doc.add_heading("Methods", level=1)
    doc.add_paragraph("Known methods.")
    if style_based:
        style = doc.styles.add_style("Custom main section", WD_STYLE_TYPE.PARAGRAPH)
        style.base_style = doc.styles["Heading 1"]
        doc.add_paragraph("Other information", style=style)
    else:
        paragraph = doc.add_paragraph("Other information")
        outline = OxmlElement("w:outlineLvl")
        outline.set(qn("w:val"), "0")
        paragraph._p.get_or_add_pPr().append(outline)
    doc.add_paragraph("Excluded content.")
    manuscript = parse(doc, tmp_path)
    assert manuscript.sections["methods"] == "Known methods."
    assert "Excluded content." not in context_text(manuscript)
    assert manuscript.text_blocks[-1].section is None


@pytest.mark.parametrize(
    "heading",
    [
        "Author Contributions",
        "Data Availability Statement",
        "Declaration of Competing Interest",
        "Ethics Statement",
    ],
)
def test_known_administrative_subsection_excluded(heading, tmp_path):
    doc = with_title()
    doc.add_heading("Conclusion", level=1)
    doc.add_paragraph("Scientific conclusion.")
    doc.add_heading(heading, level=2)
    doc.add_paragraph("Administrative text.")
    manuscript = parse(doc, tmp_path)
    assert manuscript.sections["conclusion"] == "Scientific conclusion."
    assert "Administrative text." not in context_text(manuscript)
    assert manuscript.text_blocks[-1].section is not None
    assert manuscript.text_blocks[-1].section != "conclusion"


def test_plain_recognized_heading_restores_section(tmp_path):
    doc = with_title()
    doc.add_heading("Unrecognized section", level=1)
    doc.add_paragraph("Excluded text.")
    doc.add_paragraph("1. Introduction")
    doc.add_paragraph("Known introduction.")
    manuscript = parse(doc, tmp_path)
    assert manuscript.sections["introduction"] == "Known introduction."
    assert "Excluded text." not in context_text(manuscript)


def test_explicit_body_outline_does_not_create_unknown_boundary(tmp_path):
    doc = with_title()
    doc.add_heading("Methods", level=1)
    paragraph = doc.add_paragraph("Ordinary text.", style="Heading 1")
    outline = OxmlElement("w:outlineLvl")
    outline.set(qn("w:val"), "9")
    paragraph._p.get_or_add_pPr().append(outline)
    doc.add_paragraph("Still methods.")
    manuscript = parse(doc, tmp_path)
    assert manuscript.sections["methods"] == "Ordinary text.\nStill methods."


@pytest.mark.parametrize(
    "heading,expected_section",
    [
        ("Methods", "methods"),
        ("Supplementary Materials", "supplementary_materials"),
        ("Other information", None),
    ],
)
def test_late_inline_metadata_stays_in_original_section(
    tmp_path, heading, expected_section
):
    doc = with_title()
    doc.add_paragraph("Abstract: Original abstract.")
    doc.add_paragraph("Keywords: ICP-MS; palladium")
    doc.add_heading(heading, level=1)
    doc.add_paragraph("Abstract: Later source text.")
    doc.add_paragraph("Keywords: Later terms.")
    doc.add_paragraph("Following paragraph.")

    manuscript = parse(doc, tmp_path)

    assert manuscript.abstract == "Original abstract."
    assert manuscript.keywords == ["ICP-MS", "palladium"]
    assert all(
        block.section == expected_section for block in manuscript.text_blocks[-3:]
    )
    if expected_section != "methods":
        assert "Abstract: Later source text." not in context_text(manuscript)
        assert "Following paragraph." not in context_text(manuscript)


@pytest.mark.parametrize("metadata", ["Abstract", "Keywords"])
def test_late_metadata_heading_does_not_reopen_front_matter(tmp_path, metadata):
    doc = with_title()
    doc.add_heading("Supplementary Materials", level=1)
    doc.add_heading(metadata, level=1)
    doc.add_paragraph("Later source text.")

    manuscript = parse(doc, tmp_path)

    assert manuscript.abstract == ""
    assert manuscript.keywords == []
    assert manuscript.text_blocks[-1].section is None
    assert "Later source text." not in context_text(manuscript)


def test_late_inline_metadata_without_original_abstract(tmp_path):
    doc = with_title()
    doc.add_heading("References", level=1)
    doc.add_paragraph("Abstract: Reference excerpt.")
    doc.add_paragraph("Keywords: Reference terms.")

    manuscript = parse(doc, tmp_path)

    assert manuscript.abstract == ""
    assert manuscript.keywords == []
    assert "Reference excerpt." in manuscript.sections["references"]
    assert not context_text(manuscript)
