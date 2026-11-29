
import pytest
from docx import Document

from src.editorial_pipeline.screening_models import (
    BlockType,
    TextBlock,
)

from src.ingestion.block_classifier import (
    classify_paragraph,
)

from src.ingestion.docx_parser_v2 import (
    extract_manuscript,
)


# --- BACKWARD COMPATIBILITY ---


def test_default_block_type():

    block = TextBlock(
        block_id="BLOCK-001",
        text="Example content",
    )

    assert block.block_type == BlockType.UNKNOWN


def test_explicit_block_type():

    block = TextBlock(
        block_id="BLOCK-001",
        text="Example content",
        block_type="paragraph",
    )

    assert block.block_type == BlockType.PARAGRAPH


# --- PARAGRAPH CLASSIFICATION ---


@pytest.mark.parametrize(
    "text, style, expected",
    [
        (
            "Analytical results were obtained.",
            "Normal",
            BlockType.PARAGRAPH,
        ),
        (
            "Synthetic analytical study",
            "Title",
            BlockType.TITLE,
        ),
        (
            "Materials and Methods",
            "Heading 1",
            BlockType.HEADING,
        ),
        (
            "Instrumental parameters",
            "Heading 2",
            BlockType.HEADING,
        ),
        (
            "Table 1. Validation results",
            "Normal",
            BlockType.TABLE_CAPTION,
        ),
        (
            "Table 2: Calibration parameters",
            "Normal",
            BlockType.TABLE_CAPTION,
        ),
        (
            "Table 3 – Analytical results",
            "Normal",
            BlockType.TABLE_CAPTION,
        ),
        (
            "Table 4 Analytical parameters",
            "Caption",
            BlockType.TABLE_CAPTION,
        ),
        (
            "Figure 1. Calibration curve",
            "Normal",
            BlockType.FIGURE_CAPTION,
        ),
        (
            "Fig. 2. Chromatogram",
            "Normal",
            BlockType.FIGURE_CAPTION,
        ),
        (
            "Figure 3: Experimental results",
            "Normal",
            BlockType.FIGURE_CAPTION,
        ),
        (
            "Figure 4 Chromatograms",
            "Caption",
            BlockType.FIGURE_CAPTION,
        ),
        (
            "Table 1 shows the results.",
            "Normal",
            BlockType.PARAGRAPH,
        ),
        (
            "Figure 2 presents the results.",
            "Normal",
            BlockType.PARAGRAPH,
        ),
        (
            "As shown in Table 3, recovery was 99%.",
            "Normal",
            BlockType.PARAGRAPH,
        ),
        (
            "The results are shown in Fig. 2.",
            "Normal",
            BlockType.PARAGRAPH,
        ),
        (
            "Unrecognized caption",
            "Caption",
            BlockType.UNKNOWN,
        ),
        (
            "",
            "Normal",
            BlockType.UNKNOWN,
        ),
        (
            "   ",
            "Normal",
            BlockType.UNKNOWN,
        ),
        (
            "TABLE 12. Analytical performance",
            "Normal",
            BlockType.TABLE_CAPTION,
        ),
    ],
)
def test_paragraph_classification(
    text,
    style,
    expected,
):

    assert classify_paragraph(
        text,
        style,
    ) == expected


# --- EXPLICIT CLASSIFICATION ---


def test_explicit_title_classification():

    result = classify_paragraph(
        "Synthetic manuscript",
        "Normal",
        is_title=True,
    )

    assert result == BlockType.TITLE


def test_explicit_heading_classification():

    result = classify_paragraph(
        "Results",
        "Normal",
        is_section_heading=True,
    )

    assert result == BlockType.HEADING


# --- DOCX INTEGRATION ---


@pytest.fixture
def classified_document(tmp_path):

    path = tmp_path / "classified_document.docx"

    doc = Document()

    doc.add_heading(
        "Synthetic analytical study",
        level=0,
    )

    doc.add_heading("Abstract", level=1)

    doc.add_paragraph(
        "This study evaluates an analytical method."
    )

    doc.add_heading("Results", level=1)

    doc.add_paragraph(
        "Table 1 shows the analytical results."
    )

    doc.add_paragraph(
        "Table 1. Validation results",
        style="Caption",
    )

    table = doc.add_table(rows=2, cols=2)

    table.cell(0, 0).text = "Parameter"
    table.cell(0, 1).text = "Result"

    table.cell(1, 0).text = "Recovery"
    table.cell(1, 1).text = "99%"

    doc.add_paragraph(
        "Figure 1. Calibration curve",
        style="Caption",
    )

    doc.add_paragraph(
        "Figure 1 presents the calibration curve."
    )

    doc.add_heading(
        "Additional observations",
        level=2,
    )

    doc.save(path)

    return path


def test_document_block_order(
    classified_document,
):

    manuscript = extract_manuscript(
        classified_document
    )

    expected = [
        BlockType.TITLE,
        BlockType.HEADING,
        BlockType.PARAGRAPH,
        BlockType.HEADING,
        BlockType.PARAGRAPH,
        BlockType.TABLE_CAPTION,
        BlockType.TABLE,
        BlockType.FIGURE_CAPTION,
        BlockType.PARAGRAPH,
        BlockType.HEADING,
    ]

    actual = [
        block.block_type
        for block in manuscript.text_blocks
    ]

    assert actual == expected


def test_table_caption_section(
    classified_document,
):

    manuscript = extract_manuscript(
        classified_document
    )

    caption = next(
        block
        for block in manuscript.text_blocks
        if block.block_type == BlockType.TABLE_CAPTION
    )

    assert caption.section == "results"


def test_table_content_preserved(
    classified_document,
):

    manuscript = extract_manuscript(
        classified_document
    )

    table = next(
        block
        for block in manuscript.text_blocks
        if block.block_type == BlockType.TABLE
    )

    assert "Recovery" in table.text
    assert "99%" in table.text
    assert table.paragraph is None


def test_full_text_preserved(
    classified_document,
):

    manuscript = extract_manuscript(
        classified_document
    )

    assert manuscript.full_text == "\n".join(
        block.text
        for block in manuscript.text_blocks
    )


def test_caption_not_inferred_as_title(
    tmp_path,
):

    path = tmp_path / "caption_first.docx"

    doc = Document()

    doc.add_paragraph(
        "Table 1. Experimental results"
    )

    doc.add_heading(
        "Actual manuscript title",
        level=0,
    )

    doc.save(path)

    manuscript = extract_manuscript(path)

    assert manuscript.title == "Actual manuscript title"

    assert (
        manuscript.text_blocks[0].block_type
        == BlockType.TABLE_CAPTION
    )


def test_block_type_serialization():

    block = TextBlock(
        block_id="BLOCK-001",
        text="Table 1. Results",
        block_type=BlockType.TABLE_CAPTION,
    )

    serialized = block.model_dump(mode="json")

    assert serialized["block_type"] == "table_caption"

    restored = TextBlock.model_validate(serialized)

    assert restored.block_type == BlockType.TABLE_CAPTION
