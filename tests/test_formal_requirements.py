
import pytest
from pydantic import ValidationError

from src.editorial_pipeline.screening_models import (
    AssessmentStatus,
    BlockType,
    JournalConfig,
    ManuscriptData,
    TextBlock,
)

from src.editorial_pipeline.screening.completeness import (
    check_completeness,
)

from src.editorial_pipeline.screening.formal_requirements import (
    check_formal_requirements,
    normalize_keyword,
)


@pytest.fixture
def manuscript():

    title = "Evaluation of an analytical method"

    keywords = [
        "ICP-MS",
        "Validation",
        "Palladium",
    ]

    abstract = "This study evaluates analytical performance."

    blocks = [
        TextBlock(
            block_id="BLOCK-0001",
            text=title,
            block_type=BlockType.TITLE,
        ),
        TextBlock(
            block_id="BLOCK-0002",
            text=abstract,
            section="abstract",
            block_type=BlockType.PARAGRAPH,
        ),
        TextBlock(
            block_id="BLOCK-0003",
            text="; ".join(keywords),
            section="keywords",
            block_type=BlockType.PARAGRAPH,
        ),
    ]

    return ManuscriptData(
        manuscript_id="MS-001",
        title=title,
        abstract=abstract,
        keywords=keywords,
        text_blocks=blocks,
        full_text="\n".join(
            block.text for block in blocks
        ),
        source_format="docx",
    )


def finding_ids(result):

    return {
        finding.finding_id
        for finding in result.findings
    }


# --- CONFIGURATION VALIDATION ---


def test_default_configuration():

    config = JournalConfig(
        journal_name="Test Journal",
    )

    assert config.abstract_required is True
    assert config.keywords_required is True
    assert config.unique_keywords_required is False

    assert config.max_title_words is None
    assert config.min_keywords is None
    assert config.max_keywords is None


@pytest.mark.parametrize(
    "fields",
    [
        {"max_title_words": 0},
        {"max_title_words": -1},
        {"min_keywords": -1},
        {"max_keywords": -1},
        {"min_keywords": 6, "max_keywords": 3},
    ],
)
def test_invalid_configuration(fields):

    with pytest.raises(ValidationError):

        JournalConfig(
            journal_name="Test Journal",
            **fields,
        )


def test_equal_keyword_limits():

    config = JournalConfig(
        journal_name="Test Journal",
        min_keywords=3,
        max_keywords=3,
    )

    assert config.min_keywords == config.max_keywords


# --- TITLE LENGTH ---


def test_title_above_limit(manuscript):

    config = JournalConfig(
        journal_name="Test Journal",
        max_title_words=4,
    )

    result = check_formal_requirements(
        manuscript,
        config,
    )

    assert "FORM-001" in finding_ids(result)


@pytest.mark.parametrize("limit", [5, 6, 20])
def test_title_within_limit(manuscript, limit):

    config = JournalConfig(
        journal_name="Test Journal",
        max_title_words=limit,
    )

    result = check_formal_requirements(
        manuscript,
        config,
    )

    assert result.findings == []


def test_missing_title(manuscript):

    manuscript.title = ""

    config = JournalConfig(
        journal_name="Test Journal",
        max_title_words=10,
    )

    result = check_formal_requirements(
        manuscript,
        config,
    )

    assert result.status == (
        AssessmentStatus.INSUFFICIENT_INFORMATION
    )


# --- KEYWORD COUNT ---


def test_too_few_keywords(manuscript):

    config = JournalConfig(
        journal_name="Test Journal",
        min_keywords=4,
    )

    result = check_formal_requirements(
        manuscript,
        config,
    )

    assert "FORM-002" in finding_ids(result)


def test_too_many_keywords(manuscript):

    config = JournalConfig(
        journal_name="Test Journal",
        max_keywords=2,
    )

    result = check_formal_requirements(
        manuscript,
        config,
    )

    assert "FORM-003" in finding_ids(result)


def test_keyword_boundary(manuscript):

    config = JournalConfig(
        journal_name="Test Journal",
        min_keywords=3,
        max_keywords=3,
    )

    result = check_formal_requirements(
        manuscript,
        config,
    )

    assert result.findings == []


def test_missing_keywords(manuscript):

    manuscript.keywords = []

    config = JournalConfig(
        journal_name="Test Journal",
        min_keywords=3,
    )

    result = check_formal_requirements(
        manuscript,
        config,
    )

    assert result.status == (
        AssessmentStatus.INSUFFICIENT_INFORMATION
    )

    assert result.findings == []


# --- DUPLICATE KEYWORDS ---


@pytest.mark.parametrize(
    "keyword, expected",
    [
        ("ICP-MS", "icp-ms"),
        ("  Mass Spectrometry ", "mass spectrometry"),
        ("mass   spectrometry", "mass spectrometry"),
    ],
)
def test_keyword_normalization(keyword, expected):

    assert normalize_keyword(keyword) == expected


def test_duplicate_keywords(manuscript):

    manuscript.keywords = [
        "ICP-MS",
        "Validation",
        "icp-ms",
    ]

    config = JournalConfig(
        journal_name="Test Journal",
        unique_keywords_required=True,
    )

    result = check_formal_requirements(
        manuscript,
        config,
    )

    assert "FORM-004" in finding_ids(result)


def test_duplicate_check_disabled(manuscript):

    manuscript.keywords = [
        "ICP-MS",
        "ICP-MS",
    ]

    config = JournalConfig(
        journal_name="Test Journal",
        unique_keywords_required=False,
    )

    result = check_formal_requirements(
        manuscript,
        config,
    )

    assert "FORM-004" not in finding_ids(result)


# --- OPTIONAL REQUIREMENTS ---


def test_optional_abstract(manuscript):

    manuscript.abstract = ""

    config = JournalConfig(
        journal_name="Test Journal",
        abstract_required=False,
        min_abstract_words=100,
    )

    result = check_completeness(
        manuscript,
        config,
    )

    assert "COMP-002" not in finding_ids(result)
    assert "COMP-003" not in finding_ids(result)


def test_optional_keywords(manuscript):

    manuscript.keywords = []

    config = JournalConfig(
        journal_name="Test Journal",
        keywords_required=False,
    )

    result = check_completeness(
        manuscript,
        config,
    )

    assert "COMP-005" not in finding_ids(result)


def test_optional_abstract_present_but_short(manuscript):

    config = JournalConfig(
        journal_name="Test Journal",
        abstract_required=False,
        min_abstract_words=100,
    )

    result = check_completeness(
        manuscript,
        config,
    )

    assert "COMP-003" in finding_ids(result)


# --- ASSESSMENT STATUS ---


def test_no_configured_checks(manuscript):

    config = JournalConfig(
        journal_name="Test Journal",
    )

    result = check_formal_requirements(
        manuscript,
        config,
    )

    assert result.status == (
        AssessmentStatus.NOT_APPLICABLE
    )


def test_all_requirements_satisfied(manuscript):

    config = JournalConfig(
        journal_name="Test Journal",
        max_title_words=20,
        min_keywords=3,
        max_keywords=6,
        unique_keywords_required=True,
    )

    result = check_formal_requirements(
        manuscript,
        config,
    )

    assert result.status == (
        AssessmentStatus.NO_ISSUES_DETECTED
    )


def test_multiple_violations(manuscript):

    config = JournalConfig(
        journal_name="Test Journal",
        max_title_words=3,
        max_keywords=2,
    )

    result = check_formal_requirements(
        manuscript,
        config,
    )

    assert finding_ids(result) == {
        "FORM-001",
        "FORM-003",
    }

    assert result.status == (
        AssessmentStatus.ISSUES_DETECTED
    )


# --- TRACEABILITY ---


def test_title_evidence(manuscript):

    config = JournalConfig(
        journal_name="Test Journal",
        max_title_words=3,
    )

    result = check_formal_requirements(
        manuscript,
        config,
    )

    assert result.findings[0].evidence[0].block_id == (
        "BLOCK-0001"
    )


def test_keyword_evidence(manuscript):

    config = JournalConfig(
        journal_name="Test Journal",
        max_keywords=2,
    )

    result = check_formal_requirements(
        manuscript,
        config,
    )

    assert result.findings[0].evidence[0].block_id == (
        "BLOCK-0003"
    )


def test_unique_assessed_block_ids(manuscript):

    config = JournalConfig(
        journal_name="Test Journal",
        min_keywords=2,
        max_keywords=6,
        unique_keywords_required=True,
    )

    result = check_formal_requirements(
        manuscript,
        config,
    )

    assert result.assessed_block_ids == [
        "BLOCK-0003"
    ]
