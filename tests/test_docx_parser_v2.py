
import pytest
from docx import Document

from src.editorial_pipeline.screening_models import ManuscriptData

from src.ingestion.docx_parser_v2 import (
    extract_manuscript,
    recognize_section,
)


@pytest.fixture
def synthetic_manuscript(tmp_path):
    path = tmp_path / "synthetic_manuscript.docx"

    doc = Document()

    doc.add_heading(
        "Determination of palladium using ICP-MS",
        level=0,
    )

    doc.add_heading("Abstract", level=1)

    doc.add_paragraph(
        "An analytical method was developed."
    )

    doc.add_paragraph(
        "Method validation demonstrated acceptable precision."
    )

    doc.add_paragraph(
        "Keywords: ICP-MS; palladium; method validation"
    )

    doc.add_heading("1. Introduction", level=1)

    doc.add_paragraph(
        "Elemental impurities require analytical control."
    )

    doc.add_heading("2. Materials and Methods", level=1)

    doc.add_paragraph(
        "An ICP-MS instrument was used."
    )

    table = doc.add_table(rows=2, cols=2)

    table.cell(0, 0).text = "Element"
    table.cell(0, 1).text = "Recovery (%)"

    table.cell(1, 0).text = "Pd"
    table.cell(1, 1).text = "98.5"

    doc.add_heading("3. Results and Discussion", level=1)

    doc.add_paragraph(
        "The palladium recovery was 98.5%."
    )

    doc.add_heading("4. Conclusions", level=1)

    doc.add_paragraph(
        "The analytical method was suitable for its intended use."
    )

    doc.save(path)

    return path


@pytest.fixture
def parsed_manuscript(synthetic_manuscript):
    return extract_manuscript(synthetic_manuscript)


# --- SECTION RECOGNITION ---


@pytest.mark.parametrize(
    "heading, expected",
    [
        ("Abstract", "abstract"),
        ("Keywords", "keywords"),
        ("1. Introduction", "introduction"),
        ("2. Materials and Methods", "methods"),
        ("3.1. Results", "results"),
        ("Results and Discussion", "results_and_discussion"),
        ("4. Conclusions", "conclusion"),
        ("REFERENCES", "references"),
        ("Data Availability:", "data_availability"),
        ("Unknown heading", None),
    ],
)
def test_section_recognition(heading, expected):
    assert recognize_section(heading) == expected


# --- METADATA EXTRACTION ---


def test_title_extraction(parsed_manuscript):
    assert parsed_manuscript.title == (
        "Determination of palladium using ICP-MS"
    )


def test_multiline_abstract(parsed_manuscript):
    assert parsed_manuscript.abstract == (
        "An analytical method was developed.\n"
        "Method validation demonstrated acceptable precision."
    )


def test_keywords_extraction(parsed_manuscript):
    assert parsed_manuscript.keywords == [
        "ICP-MS",
        "palladium",
        "method validation",
    ]


# --- SECTION EXTRACTION ---


def test_required_sections_extracted(parsed_manuscript):
    expected = {
        "abstract",
        "keywords",
        "introduction",
        "methods",
        "results_and_discussion",
        "conclusion",
    }

    assert expected.issubset(
        parsed_manuscript.sections.keys()
    )


def test_methods_section_content(parsed_manuscript):
    assert (
        "An ICP-MS instrument was used."
        in parsed_manuscript.sections["methods"]
    )


# --- TABLE EXTRACTION ---


def test_table_content_extraction(parsed_manuscript):
    assert (
        "Element | Recovery (%)"
        in parsed_manuscript.full_text
    )

    assert (
        "Pd | 98.5"
        in parsed_manuscript.sections["methods"]
    )


# --- TEXT BLOCK TRACEABILITY ---


def test_unique_block_identifiers(parsed_manuscript):
    block_ids = [
        block.block_id
        for block in parsed_manuscript.text_blocks
    ]

    assert len(block_ids) == len(set(block_ids))


def test_sequential_block_identifiers(parsed_manuscript):
    expected = [
        f"BLOCK-{i:04d}"
        for i in range(
            1,
            len(parsed_manuscript.text_blocks) + 1,
        )
    ]

    actual = [
        block.block_id
        for block in parsed_manuscript.text_blocks
    ]

    assert actual == expected


def test_document_content_order(parsed_manuscript):
    full_text = parsed_manuscript.full_text

    methods_position = full_text.index(
        "An ICP-MS instrument was used."
    )

    table_position = full_text.index("Pd | 98.5")

    results_position = full_text.index(
        "The palladium recovery was 98.5%."
    )

    assert methods_position < table_position < results_position


# --- DATA INTEGRITY ---


def test_returns_manuscript_model(parsed_manuscript):
    assert isinstance(
        parsed_manuscript,
        ManuscriptData,
    )

    assert parsed_manuscript.source_format == "docx"


def test_full_text_matches_blocks(parsed_manuscript):
    expected = "\n".join(
        block.text
        for block in parsed_manuscript.text_blocks
    )

    assert parsed_manuscript.full_text == expected


# --- ERROR HANDLING ---


def test_nonexistent_file(tmp_path):
    with pytest.raises(FileNotFoundError):
        extract_manuscript(
            tmp_path / "missing.docx"
        )


def test_unsupported_file_format(tmp_path):
    path = tmp_path / "unsupported.txt"
    path.write_text("Sample text", encoding="utf-8")

    with pytest.raises(
        ValueError,
        match="Unsupported document format",
    ):
        extract_manuscript(path)


# --- EXTRACTION WARNINGS ---


def test_missing_abstract_warning(tmp_path):
    path = tmp_path / "no_abstract.docx"

    doc = Document()
    doc.add_heading("Synthetic manuscript", level=0)
    doc.add_heading("Introduction", level=1)
    doc.add_paragraph("Sample introduction.")
    doc.save(path)

    manuscript = extract_manuscript(path)

    assert (
        "Abstract not identified"
        in manuscript.extraction_warnings
    )


def test_empty_document_warning(tmp_path):
    path = tmp_path / "empty.docx"

    doc = Document()
    doc.save(path)

    manuscript = extract_manuscript(path)

    assert manuscript.text_blocks == []

    assert (
        "No extractable text identified"
        in manuscript.extraction_warnings
    )
