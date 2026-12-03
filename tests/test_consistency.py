import pytest

from src.editorial_pipeline.screening.consistency import (
    check_consistency,
    extract_reference_numbers,
)
from src.editorial_pipeline.screening_models import (
    AssessmentStatus,
    BlockType,
    JournalConfig,
    ManuscriptData,
    TextBlock,
)


@pytest.fixture
def config():

    return JournalConfig(journal_name="Example Journal")


def create_manuscript(items):

    blocks = [
        TextBlock(
            block_id=f"BLOCK-{index:04d}",
            text=text,
            block_type=block_type,
            section="results",
        )
        for index, (block_type, text) in enumerate(items, start=1)
    ]

    return ManuscriptData(
        manuscript_id="MS-001",
        title="Synthetic analytical study",
        text_blocks=blocks,
        full_text="\n".join(block.text for block in blocks),
        source_format="docx",
    )


def finding_ids(assessment):

    return {finding.finding_id for finding in assessment.findings}


P = BlockType.PARAGRAPH
T = BlockType.TABLE_CAPTION
F = BlockType.FIGURE_CAPTION


# --- NUMBER EXTRACTION ---


@pytest.mark.parametrize(
    "sequence, expected",
    [
        ("1", {1}),
        ("1 and 2", {1, 2}),
        ("1, 2 and 3", {1, 2, 3}),
        ("1, 2, and 3", {1, 2, 3}),
        ("1-3", {1, 2, 3}),
        ("1–3", {1, 2, 3}),
        ("1—3", {1, 2, 3}),
        ("1 - 3", {1, 2, 3}),
        ("1, 3–5", {1, 3, 4, 5}),
        ("3–1", set()),
        ("", set()),
        ("0", set()),
        ("1001", set()),
        ("1–999999", set()),
    ],
)
def test_extract_reference_numbers(
    sequence,
    expected,
):

    assert extract_reference_numbers(sequence) == expected


# --- CORRECT STRUCTURE ---


def test_consistent_manuscript(config):

    manuscript = create_manuscript(
        [
            (P, "Results are shown in Table 1 and Fig. 1."),
            (T, "Table 1. Validation results."),
            (F, "Figure 1. Calibration curve."),
        ]
    )

    assessment = check_consistency(
        manuscript,
        config,
    )

    assert assessment.status == (AssessmentStatus.NO_ISSUES_DETECTED)

    assert assessment.findings == []


@pytest.mark.parametrize(
    "reference",
    [
        "Tables 1 and 2",
        "Tables 1, 2 and 3",
        "Tables 1, 2, and 3",
        "Tables 1–3",
        "Tables 1-3",
        "Tables 1—3",
    ],
)
def test_grouped_table_references(
    config,
    reference,
):

    numbers = [1, 2] if reference == "Tables 1 and 2" else [1, 2, 3]

    items = [(P, f"Results are shown in {reference}.")]

    items.extend([(T, f"Table {number}. Results.") for number in numbers])

    manuscript = create_manuscript(items)

    assessment = check_consistency(
        manuscript,
        config,
    )

    assert assessment.findings == []


@pytest.mark.parametrize(
    "reference",
    [
        "Figure 1",
        "Fig. 1",
        "Figures 1–2",
        "Figs. 1 and 2",
    ],
)
def test_figure_reference_formats(
    config,
    reference,
):

    items = [
        (P, f"Results are shown in {reference}."),
        (F, "Figure 1. Results."),
    ]

    if reference.startswith(("Figures", "Figs")):
        items.append((F, "Figure 2. Additional results."))

    manuscript = create_manuscript(items)

    assessment = check_consistency(
        manuscript,
        config,
    )

    assert assessment.findings == []


# --- DUPLICATE CAPTIONS ---


def test_duplicate_table_number(config):

    manuscript = create_manuscript(
        [
            (P, "See Table 1."),
            (T, "Table 1. Recovery."),
            (T, "Table 1. Precision."),
        ]
    )

    assessment = check_consistency(
        manuscript,
        config,
    )

    assert "CONS-001-1" in finding_ids(assessment)


def test_duplicate_figure_number(config):

    manuscript = create_manuscript(
        [
            (P, "See Figure 1."),
            (F, "Figure 1. Chromatogram."),
            (F, "Figure 1. Calibration curve."),
        ]
    )

    assessment = check_consistency(
        manuscript,
        config,
    )

    assert "CONS-002-1" in finding_ids(assessment)


# --- NUMBERING GAPS ---


def test_table_numbering_gap(config):

    manuscript = create_manuscript(
        [
            (P, "See Tables 1 and 3."),
            (T, "Table 1. Recovery."),
            (T, "Table 3. Precision."),
        ]
    )

    assessment = check_consistency(
        manuscript,
        config,
    )

    assert "CONS-003" in finding_ids(assessment)


def test_figure_numbering_gap(config):

    manuscript = create_manuscript(
        [
            (P, "See Figures 1 and 3."),
            (F, "Figure 1. Chromatogram."),
            (F, "Figure 3. Calibration curve."),
        ]
    )

    assessment = check_consistency(
        manuscript,
        config,
    )

    assert "CONS-004" in finding_ids(assessment)


# --- MISSING CAPTIONS ---


def test_table_reference_without_caption(config):

    manuscript = create_manuscript(
        [
            (P, "See Table 1."),
        ]
    )

    assessment = check_consistency(
        manuscript,
        config,
    )

    assert "CONS-005-1" in finding_ids(assessment)


def test_figure_reference_without_caption(config):

    manuscript = create_manuscript(
        [
            (P, "See Fig. 2."),
        ]
    )

    assessment = check_consistency(
        manuscript,
        config,
    )

    assert "CONS-006-2" in finding_ids(assessment)


# --- MISSING REFERENCES ---


def test_table_caption_without_reference(config):

    manuscript = create_manuscript(
        [
            (T, "Table 1. Results."),
        ]
    )

    assessment = check_consistency(
        manuscript,
        config,
    )

    assert "CONS-007-1" in finding_ids(assessment)


def test_figure_caption_without_reference(config):

    manuscript = create_manuscript(
        [
            (F, "Figure 1. Results."),
        ]
    )

    assessment = check_consistency(
        manuscript,
        config,
    )

    assert "CONS-008-1" in finding_ids(assessment)


def test_caption_is_not_its_own_reference(config):

    manuscript = create_manuscript(
        [
            (T, "Table 1. Results."),
        ]
    )

    assessment = check_consistency(
        manuscript,
        config,
    )

    assert finding_ids(assessment) == {"CONS-007-1"}


# --- EXCLUDED CONTENT ---


def test_bibliography_excluded(config):

    manuscript = create_manuscript(
        [
            (P, "See Table 1."),
            (T, "Table 1. Results."),
            (P, "Reference discussing Figure 9."),
        ]
    )

    manuscript.text_blocks[-1].section = "references"

    assessment = check_consistency(
        manuscript,
        config,
    )

    assert assessment.findings == []


def test_supplementary_section_excluded(config):

    manuscript = create_manuscript(
        [
            (P, "See Table 1."),
            (T, "Table 1. Results."),
            (P, "See Figure 9."),
        ]
    )

    manuscript.text_blocks[-1].section = "supplementary_materials"

    assessment = check_consistency(
        manuscript,
        config,
    )

    assert assessment.findings == []


def test_table_content_not_treated_as_reference(config):

    manuscript = create_manuscript(
        [
            (P, "See Table 1."),
            (T, "Table 1. Results."),
            (BlockType.TABLE, "Figure 9 | 99%"),
        ]
    )

    assessment = check_consistency(
        manuscript,
        config,
    )

    assert assessment.findings == []


# --- TRACEABILITY ---


def test_evidence_identifiers(config):

    manuscript = create_manuscript(
        [
            (P, "See Table 2."),
        ]
    )

    assessment = check_consistency(
        manuscript,
        config,
    )

    finding = assessment.findings[0]

    assert finding.evidence[0].block_id == ("BLOCK-0001")

    assert finding.evidence[0].quote == ("See Table 2.")


def test_repeated_reference_evidence_deduplicated(config):

    manuscript = create_manuscript(
        [
            (P, "Table 1 is discussed in Table 1."),
        ]
    )

    assessment = check_consistency(
        manuscript,
        config,
    )

    finding = assessment.findings[0]

    assert len(finding.evidence) == 1


def test_duplicate_caption_evidence(config):

    manuscript = create_manuscript(
        [
            (P, "See Table 1."),
            (T, "Table 1. Recovery."),
            (T, "Table 1. Precision."),
        ]
    )

    assessment = check_consistency(
        manuscript,
        config,
    )

    finding = next(
        finding for finding in assessment.findings if finding.finding_id == "CONS-001-1"
    )

    assert len(finding.evidence) == 2


# --- LIMITATIONS ---


def test_empty_manuscript(config):

    manuscript = create_manuscript([])

    assessment = check_consistency(
        manuscript,
        config,
    )

    assert assessment.status == (AssessmentStatus.INSUFFICIENT_INFORMATION)


def test_unclassified_blocks(config):

    manuscript = create_manuscript(
        [
            (BlockType.UNKNOWN, "See Table 1."),
        ]
    )

    assessment = check_consistency(
        manuscript,
        config,
    )

    assert assessment.status == (AssessmentStatus.INSUFFICIENT_INFORMATION)

    assert assessment.findings == []


def test_extraction_warning(config):

    manuscript = create_manuscript(
        [
            (P, "See Table 1."),
            (T, "Table 1. Results."),
        ]
    )

    manuscript.extraction_warnings = ["Image content not assessed"]

    assessment = check_consistency(
        manuscript,
        config,
    )

    assert assessment.status == (AssessmentStatus.INSUFFICIENT_INFORMATION)


def test_unique_finding_ids(config):

    manuscript = create_manuscript(
        [
            (P, "See Tables 1–3 and Figures 1–3."),
            (T, "Table 1. Results."),
            (T, "Table 3. Results."),
            (T, "Table 3. Additional results."),
            (F, "Figure 1. Results."),
            (F, "Figure 3. Results."),
        ]
    )

    assessment = check_consistency(
        manuscript,
        config,
    )

    ids = [finding.finding_id for finding in assessment.findings]

    assert len(ids) == len(set(ids))
