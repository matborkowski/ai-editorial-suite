
import base64
from io import BytesIO

import pytest
from docx import Document


from src.ingestion.docx_parser_v2 import (
    extract_manuscript,
    DocumentParsingError,
)


def test_inline_abstract(tmp_path):
    path = tmp_path / "inline_abstract.docx"

    doc = Document()
    doc.add_heading("Synthetic research manuscript", level=0)
    doc.add_paragraph("Abstract: This study evaluates a new method.")
    doc.add_heading("Introduction", level=1)
    doc.add_paragraph("Introduction text.")
    doc.save(path)

    manuscript = extract_manuscript(path)

    assert manuscript.abstract == (
        "This study evaluates a new method."
    )


def test_repeated_sections(tmp_path):
    path = tmp_path / "repeated_sections.docx"

    doc = Document()
    doc.add_heading("Synthetic manuscript", level=0)

    doc.add_heading("Results", level=1)
    doc.add_paragraph("First result.")

    doc.add_heading("Discussion", level=1)
    doc.add_paragraph("Discussion text.")

    doc.add_heading("Results", level=1)
    doc.add_paragraph("Second result.")

    doc.save(path)

    manuscript = extract_manuscript(path)

    assert manuscript.sections["results"] == (
        "First result.\nSecond result."
    )


def test_document_without_heading_styles(tmp_path):
    path = tmp_path / "plain_document.docx"

    doc = Document()
    doc.add_paragraph("Synthetic research manuscript")
    doc.add_paragraph("Abstract")
    doc.add_paragraph("This is the abstract.")
    doc.add_paragraph("1. Introduction")
    doc.add_paragraph("This is the introduction.")
    doc.save(path)

    manuscript = extract_manuscript(path)

    assert manuscript.title == (
        "Synthetic research manuscript"
    )

    assert manuscript.abstract == (
        "This is the abstract."
    )

    assert "introduction" in manuscript.sections


def test_multiline_keywords(tmp_path):
    path = tmp_path / "multiline_keywords.docx"

    doc = Document()
    doc.add_heading("Synthetic manuscript", level=0)
    doc.add_heading("Keywords", level=1)
    doc.add_paragraph("ICP-MS; palladium")
    doc.add_paragraph("method validation; ICP-MS")
    doc.add_heading("Introduction", level=1)
    doc.add_paragraph("Introduction text.")
    doc.save(path)

    manuscript = extract_manuscript(path)

    assert manuscript.keywords == [
        "ICP-MS",
        "palladium",
        "method validation",
    ]


def test_custom_subsection_content_preserved(tmp_path):
    path = tmp_path / "custom_subsection.docx"

    doc = Document()
    doc.add_heading("Synthetic manuscript", level=0)
    doc.add_heading("Materials and Methods", level=1)
    doc.add_heading("2.1. Instrumentation", level=2)
    doc.add_paragraph("An ICP-MS instrument was used.")
    doc.save(path)

    manuscript = extract_manuscript(path)

    assert (
        "2.1. Instrumentation"
        in manuscript.sections["methods"]
    )

    assert (
        "An ICP-MS instrument was used."
        in manuscript.sections["methods"]
    )


def test_stable_block_identifiers(tmp_path):
    path = tmp_path / "stable_blocks.docx"

    doc = Document()
    doc.add_heading("Synthetic manuscript", level=0)
    doc.add_heading("Abstract", level=1)
    doc.add_paragraph("Abstract text.")
    doc.save(path)

    first = extract_manuscript(path)
    second = extract_manuscript(path)

    first_blocks = [
        block.model_dump()
        for block in first.text_blocks
    ]

    second_blocks = [
        block.model_dump()
        for block in second.text_blocks
    ]

    assert first_blocks == second_blocks


def test_corrupted_docx(tmp_path):
    path = tmp_path / "corrupted.docx"

    path.write_bytes(b"This is not a DOCX file")

    with pytest.raises(
        DocumentParsingError,
        match="Invalid or corrupted DOCX document",
    ):
        extract_manuscript(path)


def test_paragraph_with_text_and_image(tmp_path):
    path = tmp_path / "text_and_image.docx"

    image_data = base64.b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAAB"
        "CAQAAAC1HAwCAAAAC0lEQVR42mP8"
        "/x8AAwMCAO+jf2sAAAAASUVORK5CYII="
    )

    doc = Document()
    doc.add_heading("Synthetic manuscript", level=0)
    doc.add_heading("Results", level=1)

    paragraph = doc.add_paragraph(
        "The experimental results are presented below."
    )

    paragraph.add_run().add_picture(
        BytesIO(image_data)
    )

    doc.save(path)

    manuscript = extract_manuscript(path)

    assert (
        "The experimental results are presented below."
        in manuscript.full_text
    )

    assert any(
        "Image detected" in warning
        for warning in manuscript.extraction_warnings
    )


def test_nested_table_warning(tmp_path):
    path = tmp_path / "nested_table.docx"

    doc = Document()
    doc.add_heading("Synthetic manuscript", level=0)
    doc.add_heading("Results", level=1)

    table = doc.add_table(rows=1, cols=1)

    nested = table.cell(0, 0).add_table(
        rows=1,
        cols=1,
    )

    nested.cell(0, 0).text = "Nested data"

    doc.save(path)

    manuscript = extract_manuscript(path)

    assert (
        "Nested table content may be incomplete"
        in manuscript.extraction_warnings
    )


def test_merged_table_cells_warning(tmp_path):
    path = tmp_path / "merged_cells.docx"

    doc = Document()
    doc.add_heading("Synthetic manuscript", level=0)
    doc.add_heading("Results", level=1)

    table = doc.add_table(rows=2, cols=2)

    merged = table.cell(0, 0).merge(
        table.cell(0, 1)
    )

    merged.text = "Combined header"

    table.cell(1, 0).text = "Palladium"
    table.cell(1, 1).text = "98.5"

    doc.save(path)

    manuscript = extract_manuscript(path)

    assert any(
        "merged" in warning.lower()
        for warning in manuscript.extraction_warnings
    )
