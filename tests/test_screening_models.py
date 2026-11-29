
import json

import pytest
from pydantic import ValidationError

from src.editorial_pipeline.screening_models import (
    AssessmentCategory,
    Severity,
    EvidenceStatus,
    TextBlock,
    Evidence,
    Finding,
)


@pytest.fixture
def valid_finding_data():
    return {
        "finding_id": "METH-001",
        "category": "methodology",
        "severity": "major",
        "title": "Incomplete method validation",
        "description": "Validation parameters are not fully reported.",
        "recommended_action": "Verify method validation results.",
    }


# --- TEXT BLOCK TESTS ---


def test_valid_text_block():
    block = TextBlock(
        block_id="BLOCK-001",
        text="The analytical method was validated.",
        section="Materials and Methods",
        page=5,
        paragraph=12,
    )

    assert block.block_id == "BLOCK-001"
    assert block.page == 5
    assert block.paragraph == 12


def test_empty_text_block():
    with pytest.raises(ValidationError):
        TextBlock(
            block_id="BLOCK-001",
            text="",
        )


def test_invalid_page_number():
    with pytest.raises(ValidationError):
        TextBlock(
            block_id="BLOCK-001",
            text="Sample text",
            page=0,
        )


def test_invalid_paragraph_number():
    with pytest.raises(ValidationError):
        TextBlock(
            block_id="BLOCK-001",
            text="Sample text",
            paragraph=-1,
        )


# --- EVIDENCE TESTS ---


def test_valid_evidence():
    evidence = Evidence(
        block_id="BLOCK-001",
        quote="The analytical method was validated.",
    )

    assert evidence.block_id == "BLOCK-001"
    assert evidence.quote == "The analytical method was validated."


def test_empty_evidence_quote():
    with pytest.raises(ValidationError):
        Evidence(
            block_id="BLOCK-001",
            quote="",
        )


def test_default_evidence_status():
    evidence = Evidence(
        block_id="BLOCK-001",
        quote="Sample evidence",
    )

    assert evidence.status == EvidenceStatus.NOT_VERIFIED


# --- FINDING TESTS ---


def test_valid_finding(valid_finding_data):
    evidence = Evidence(
        block_id="BLOCK-001",
        quote="The analytical method was validated.",
    )

    finding = Finding(
        **valid_finding_data,
        evidence=[evidence],
    )

    assert finding.finding_id == "METH-001"
    assert finding.category == AssessmentCategory.METHODOLOGY
    assert finding.severity == Severity.MAJOR
    assert len(finding.evidence) == 1


def test_invalid_assessment_category(valid_finding_data):
    valid_finding_data["category"] = "unknown_category"

    with pytest.raises(ValidationError):
        Finding(**valid_finding_data)


def test_invalid_severity(valid_finding_data):
    valid_finding_data["severity"] = "extreme"

    with pytest.raises(ValidationError):
        Finding(**valid_finding_data)


def test_finding_without_evidence(valid_finding_data):
    finding = Finding(**valid_finding_data)

    assert finding.evidence == []


def test_finding_json_serialization(valid_finding_data):
    finding = Finding(**valid_finding_data)

    result = json.loads(finding.model_dump_json())

    assert result["finding_id"] == "METH-001"
    assert result["category"] == "methodology"
    assert result["severity"] == "major"
    assert result["evidence"] == []


from src.editorial_pipeline.screening_models import (
    AssessmentStatus,
    ManuscriptData,
    CategoryAssessment,
    ScreeningReport,
    JournalConfig,
)


# --- MANUSCRIPT DATA TESTS ---


def test_valid_manuscript():
    manuscript = ManuscriptData(
        manuscript_id="MS-001",
        title="Synthetic research article",
        source_format="docx",
    )

    assert manuscript.manuscript_id == "MS-001"
    assert manuscript.source_format == "docx"
    assert manuscript.text_blocks == []


def test_duplicate_block_ids():
    block = TextBlock(
        block_id="BLOCK-001",
        text="Sample text",
    )

    with pytest.raises(ValidationError):
        ManuscriptData(
            manuscript_id="MS-001",
            text_blocks=[block, block],
        )


def test_independent_manuscript_defaults():
    first = ManuscriptData(manuscript_id="MS-001")
    second = ManuscriptData(manuscript_id="MS-002")

    first.keywords.append("ICP-MS")

    assert second.keywords == []


# --- CATEGORY ASSESSMENT TESTS ---


def test_default_assessment_status():
    assessment = CategoryAssessment(
        category="methodology",
    )

    assert assessment.status == AssessmentStatus.NOT_ASSESSED


def test_valid_category_assessment(valid_finding_data):
    finding = Finding(**valid_finding_data)

    assessment = CategoryAssessment(
        category="methodology",
        status="issues_detected",
        findings=[finding],
    )

    assert len(assessment.findings) == 1


def test_inconsistent_finding_category(valid_finding_data):
    finding = Finding(**valid_finding_data)

    with pytest.raises(ValidationError):
        CategoryAssessment(
            category="statistics",
            status="issues_detected",
            findings=[finding],
        )


def test_issues_detected_without_findings():
    with pytest.raises(ValidationError):
        CategoryAssessment(
            category="methodology",
            status="issues_detected",
        )


@pytest.mark.parametrize(
    "status",
    [
        "no_issues_detected",
        "not_assessed",
        "not_applicable",
    ],
)
def test_incompatible_assessment_status(
    valid_finding_data, status
):
    finding = Finding(**valid_finding_data)

    with pytest.raises(ValidationError):
        CategoryAssessment(
            category="methodology",
            status=status,
            findings=[finding],
        )


def test_duplicate_assessed_block_ids():
    with pytest.raises(ValidationError):
        CategoryAssessment(
            category="methodology",
            assessed_block_ids=["BLOCK-001", "BLOCK-001"],
        )


# --- SCREENING REPORT TESTS ---


def test_empty_screening_report():
    report = ScreeningReport(
        report_id="REP-001",
        manuscript_id="MS-001",
    )

    assert report.total_findings == 0
    assert report.human_verification_required is True


def test_report_finding_counts(valid_finding_data):
    first = Finding(**valid_finding_data)

    second = Finding(
        **{
            **valid_finding_data,
            "finding_id": "METH-002",
            "severity": "minor",
        }
    )

    assessment = CategoryAssessment(
        category="methodology",
        status="issues_detected",
        findings=[first, second],
    )

    report = ScreeningReport(
        report_id="REP-001",
        manuscript_id="MS-001",
        assessments=[assessment],
    )

    assert report.total_findings == 2

    assert report.severity_counts == {
        "critical": 0,
        "major": 1,
        "minor": 1,
        "info": 0,
    }


def test_duplicate_assessment_categories():
    assessment = CategoryAssessment(
        category="methodology",
    )

    with pytest.raises(ValidationError):
        ScreeningReport(
            report_id="REP-001",
            manuscript_id="MS-001",
            assessments=[assessment, assessment],
        )


def test_duplicate_finding_ids(valid_finding_data):
    finding = Finding(**valid_finding_data)

    assessment = CategoryAssessment(
        category="methodology",
        status="issues_detected",
        findings=[finding, finding],
    )

    with pytest.raises(ValidationError):
        ScreeningReport(
            report_id="REP-001",
            manuscript_id="MS-001",
            assessments=[assessment],
        )


def test_human_verification_cannot_be_disabled():
    with pytest.raises(ValidationError):
        ScreeningReport(
            report_id="REP-001",
            manuscript_id="MS-001",
            human_verification_required=False,
        )


# --- JOURNAL CONFIGURATION TESTS ---


def test_valid_journal_config():
    config = JournalConfig(
        journal_name="Example Journal",
        min_abstract_words=150,
        max_abstract_words=300,
    )

    assert config.min_abstract_words == 150
    assert config.max_abstract_words == 300


def test_invalid_abstract_limits():
    with pytest.raises(ValidationError):
        JournalConfig(
            journal_name="Example Journal",
            min_abstract_words=300,
            max_abstract_words=150,
        )


def test_negative_abstract_limit():
    with pytest.raises(ValidationError):
        JournalConfig(
            journal_name="Example Journal",
            min_abstract_words=-1,
        )


def test_default_ai_permissions():
    config = JournalConfig(
        journal_name="Example Journal",
    )

    assert config.external_ai_allowed is False
    assert config.local_ai_allowed is False


def test_empty_journal_name():
    with pytest.raises(ValidationError):
        JournalConfig(journal_name="")
