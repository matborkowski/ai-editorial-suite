
import pytest

from src.editorial_pipeline.screening_models import (
    AssessmentStatus,
    JournalConfig,
    ManuscriptData,
    TextBlock,
)

from src.editorial_pipeline.screening.completeness import (
    check_completeness,
    count_words,
    normalize_required_section,
)


@pytest.fixture
def journal_config():

    return JournalConfig(
        journal_name="Example Journal",
        min_abstract_words=5,
        max_abstract_words=20,
        required_sections=[
            "introduction",
            "methods",
            "results",
            "discussion",
            "conclusion",
        ],
    )


@pytest.fixture
def complete_manuscript():

    abstract = (
        "This study evaluates a new analytical method."
    )

    return ManuscriptData(
        manuscript_id="MS-001",
        title="Synthetic analytical study",
        abstract=abstract,
        keywords=["ICP-MS", "palladium"],
        sections={
            "abstract": abstract,
            "introduction": "Introduction text.",
            "methods": "Experimental procedure.",
            "results": "Experimental results.",
            "discussion": "Discussion of results.",
            "conclusion": "Final conclusions.",
        },
        text_blocks=[
            TextBlock(
                block_id="BLOCK-001",
                text=abstract,
                section="abstract",
            ),
        ],
        full_text=abstract,
        source_format="docx",
    )


def finding_ids(assessment):

    return {
        finding.finding_id
        for finding in assessment.findings
    }


# --- WORD COUNT ---


@pytest.mark.parametrize(
    "text, expected",
    [
        ("", 0),
        ("One two three", 3),
        ("ICP-MS analysis", 2),
        ("The method's precision", 3),
        ("One\nTwo\tThree", 3),
        ("   ", 0),
    ],
)
def test_word_count(text, expected):

    assert count_words(text) == expected


# --- SECTION NORMALIZATION ---


@pytest.mark.parametrize(
    "name, expected",
    [
        ("Materials and Methods", "methods"),
        ("2. Materials and Methods", "methods"),
        ("Conclusions", "conclusion"),
        ("Results and Discussion", "results_and_discussion"),
        ("results_and_discussion", "results_and_discussion"),
        ("Data Availability", "data_availability"),
    ],
)
def test_section_normalization(name, expected):

    assert normalize_required_section(name) == expected


# --- COMPLETE MANUSCRIPT ---


def test_complete_manuscript(
    complete_manuscript,
    journal_config,
):

    assessment = check_completeness(
        complete_manuscript,
        journal_config,
    )

    assert assessment.status == (
        AssessmentStatus.NO_ISSUES_DETECTED
    )

    assert assessment.findings == []


# --- MISSING METADATA ---


def test_missing_title(
    complete_manuscript,
    journal_config,
):

    complete_manuscript.title = ""

    assessment = check_completeness(
        complete_manuscript,
        journal_config,
    )

    assert "COMP-001" in finding_ids(assessment)


def test_missing_abstract(
    complete_manuscript,
    journal_config,
):

    complete_manuscript.abstract = ""

    assessment = check_completeness(
        complete_manuscript,
        journal_config,
    )

    assert "COMP-002" in finding_ids(assessment)

    assert "COMP-003" not in finding_ids(assessment)


def test_missing_keywords(
    complete_manuscript,
    journal_config,
):

    complete_manuscript.keywords = []

    assessment = check_completeness(
        complete_manuscript,
        journal_config,
    )

    assert "COMP-005" in finding_ids(assessment)


# --- ABSTRACT LENGTH ---


def test_abstract_too_short(
    complete_manuscript,
    journal_config,
):

    complete_manuscript.abstract = "Short abstract."

    assessment = check_completeness(
        complete_manuscript,
        journal_config,
    )

    assert "COMP-003" in finding_ids(assessment)


def test_abstract_too_long(
    complete_manuscript,
    journal_config,
):

    complete_manuscript.abstract = "word " * 21

    assessment = check_completeness(
        complete_manuscript,
        journal_config,
    )

    assert "COMP-004" in finding_ids(assessment)


@pytest.mark.parametrize("word_count", [5, 20])
def test_abstract_boundary_values(
    complete_manuscript,
    journal_config,
    word_count,
):

    complete_manuscript.abstract = "word " * word_count

    assessment = check_completeness(
        complete_manuscript,
        journal_config,
    )

    assert "COMP-003" not in finding_ids(assessment)
    assert "COMP-004" not in finding_ids(assessment)


def test_abstract_without_configured_limits(
    complete_manuscript,
):

    config = JournalConfig(
        journal_name="Test Journal",
    )

    complete_manuscript.abstract = "word " * 500

    assessment = check_completeness(
        complete_manuscript,
        config,
    )

    assert "COMP-003" not in finding_ids(assessment)
    assert "COMP-004" not in finding_ids(assessment)


# --- REQUIRED SECTIONS ---


def test_missing_required_section(
    complete_manuscript,
    journal_config,
):

    del complete_manuscript.sections["methods"]

    assessment = check_completeness(
        complete_manuscript,
        journal_config,
    )

    assert (
        "COMP-006-METHODS"
        in finding_ids(assessment)
    )


def test_empty_required_section(
    complete_manuscript,
    journal_config,
):

    complete_manuscript.sections["methods"] = "   "

    assessment = check_completeness(
        complete_manuscript,
        journal_config,
    )

    assert (
        "COMP-007-METHODS"
        in finding_ids(assessment)
    )


def test_combined_results_and_discussion(
    complete_manuscript,
    journal_config,
):

    del complete_manuscript.sections["results"]
    del complete_manuscript.sections["discussion"]

    complete_manuscript.sections[
        "results_and_discussion"
    ] = "Combined results and discussion."

    assessment = check_completeness(
        complete_manuscript,
        journal_config,
    )

    assert assessment.findings == []


def test_duplicate_required_sections(
    complete_manuscript,
    journal_config,
):

    del complete_manuscript.sections["methods"]

    journal_config = JournalConfig.model_validate({
        **journal_config.model_dump(),
        "required_sections": ["methods", "Materials and Methods", "methods"],
    })

    assessment = check_completeness(
        complete_manuscript,
        journal_config,
    )

    assert len(assessment.findings) == 1


# --- EXTRACTION LIMITATIONS ---


def test_extraction_warning(
    complete_manuscript,
    journal_config,
):

    complete_manuscript.extraction_warnings = [
        "Merged table cells detected"
    ]

    assessment = check_completeness(
        complete_manuscript,
        journal_config,
    )

    assert "COMP-008-001" in finding_ids(assessment)

    assert assessment.status == (
        AssessmentStatus.INSUFFICIENT_INFORMATION
    )


def test_duplicate_extraction_warnings(
    complete_manuscript,
    journal_config,
):

    complete_manuscript.extraction_warnings = [
        "Image not assessed",
        "Image not assessed",
    ]

    assessment = check_completeness(
        complete_manuscript,
        journal_config,
    )

    assert len(assessment.findings) == 1


def test_empty_manuscript(journal_config):

    manuscript = ManuscriptData(
        manuscript_id="MS-EMPTY",
    )

    assessment = check_completeness(
        manuscript,
        journal_config,
    )

    assert assessment.status == (
        AssessmentStatus.INSUFFICIENT_INFORMATION
    )

    assert assessment.findings == []


# --- TRACEABILITY ---


def test_assessed_block_identifiers(
    complete_manuscript,
    journal_config,
):

    assessment = check_completeness(
        complete_manuscript,
        journal_config,
    )

    assert assessment.assessed_block_ids == [
        "BLOCK-001"
    ]


def test_abstract_finding_evidence(
    complete_manuscript,
    journal_config,
):

    journal_config = JournalConfig.model_validate({
        **journal_config.model_dump(), "min_abstract_words": 10,
    })

    assessment = check_completeness(
        complete_manuscript,
        journal_config,
    )

    finding = next(
        finding
        for finding in assessment.findings
        if finding.finding_id == "COMP-003"
    )

    assert finding.evidence

    assert finding.evidence[0].block_id == (
        "BLOCK-001"
    )

    assert finding.evidence[0].quote == (
        complete_manuscript.text_blocks[0].text
    )


def test_unique_finding_identifiers(
    complete_manuscript,
    journal_config,
):

    complete_manuscript.sections = {}

    assessment = check_completeness(
        complete_manuscript,
        journal_config,
    )

    identifiers = [
        finding.finding_id
        for finding in assessment.findings
    ]

    assert len(identifiers) == len(set(identifiers))
