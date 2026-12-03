
from unittest.mock import Mock

import pytest

from docx import Document
from pydantic import ValidationError

from src.editorial_pipeline.screening_models import (
    AssessmentCategory,
    AssessmentStatus,
    CategoryAssessment,
    JournalConfig,
    ScreeningReport,
)

from src.editorial_pipeline.privacy_models import (
    ProcessingRequest,
)

from src.editorial_pipeline.secure_pipeline import (
    PipelineStatus,
)

from src.editorial_pipeline.screening_pipeline import (
    ScreeningPipeline,
)

from src.editorial_pipeline.screening.deterministic_engine import (
    DeterministicScreeningEngine,
    merge_assessments,
)

from src.ingestion.docx_parser_v2 import (
    extract_manuscript,
)


@pytest.fixture
def journal_config():

    return JournalConfig(
        journal_name="Synthetic Journal",
        min_abstract_words=5,
        max_abstract_words=50,
        max_title_words=20,
        min_keywords=2,
        max_keywords=5,
        unique_keywords_required=True,
        required_sections=[
            "methods",
            "results",
        ],
    )


@pytest.fixture
def demo_request():

    return ProcessingRequest(
        classification="synthetic",
        mode="demo",
    )


@pytest.fixture
def document_path(tmp_path):

    path = tmp_path / "synthetic_manuscript.docx"

    doc = Document()

    doc.add_heading(
        "Evaluation of an analytical method",
        level=0,
    )

    doc.add_heading("Abstract", level=1)

    doc.add_paragraph(
        "This study evaluates a new analytical method."
    )

    doc.add_paragraph(
        "Keywords: ICP-MS; validation; palladium"
    )

    doc.add_heading(
        "Materials and Methods",
        level=1,
    )

    doc.add_paragraph(
        "An ICP-MS instrument was used."
    )

    doc.add_heading("Results", level=1)

    doc.add_paragraph(
        "The results are presented in Table 1."
    )

    doc.add_paragraph(
        "Table 1. Analytical results.",
        style="Caption",
    )

    table = doc.add_table(rows=2, cols=2)

    table.cell(0, 0).text = "Parameter"
    table.cell(0, 1).text = "Value"
    table.cell(1, 0).text = "Recovery"
    table.cell(1, 1).text = "99%"

    doc.save(path)

    return path


@pytest.fixture
def manuscript(document_path):

    return extract_manuscript(document_path)


def get_assessment(report, category):

    return next(
        assessment
        for assessment in report.assessments
        if assessment.category == category
    )


def all_finding_ids(report):

    return {
        finding.finding_id
        for assessment in report.assessments
        for finding in assessment.findings
    }


# --- CONFIGURATION VALIDATION ---


@pytest.mark.parametrize(
    "fields",
    [
        {
            "abstract_required": False,
            "required_sections": ["abstract"],
        },
        {
            "keywords_required": False,
            "required_sections": ["keywords"],
        },
        {
            "keywords_required": False,
            "required_sections": ["Key Words"],
        },
        {
            "keywords_required": True,
            "max_keywords": 0,
        },
    ],
)
def test_conflicting_configuration(fields):

    with pytest.raises(ValidationError):

        JournalConfig(
            journal_name="Test Journal",
            **fields,
        )


# --- KEYWORD EXTRACTION ---


def test_duplicate_keywords_preserved(tmp_path):

    path = tmp_path / "duplicates.docx"

    doc = Document()

    doc.add_heading("Synthetic study", level=0)

    doc.add_paragraph(
        "Abstract: Synthetic analytical study."
    )

    doc.add_paragraph(
        "Keywords: ICP-MS; ICP-MS; validation"
    )

    doc.save(path)

    manuscript = extract_manuscript(path)

    assert manuscript.keywords == [
        "ICP-MS",
        "ICP-MS",
        "validation",
    ]


def test_duplicate_keywords_detected_end_to_end(
    tmp_path,
    journal_config,
    demo_request,
):

    path = tmp_path / "duplicates.docx"

    doc = Document()

    doc.add_heading("Synthetic study", level=0)

    doc.add_paragraph(
        "Abstract: This is a synthetic analytical study."
    )

    doc.add_paragraph(
        "Keywords: ICP-MS; ICP-MS; validation"
    )

    doc.save(path)

    result = ScreeningPipeline().run(
        path,
        demo_request,
        journal_config,
    )

    assert result.status == PipelineStatus.COMPLETED

    assert "FORM-004" in all_finding_ids(result.report)


# --- ASSESSMENT MERGING ---


@pytest.mark.parametrize(
    "first, second, expected",
    [
        (
            AssessmentStatus.NO_ISSUES_DETECTED,
            AssessmentStatus.NOT_APPLICABLE,
            AssessmentStatus.NO_ISSUES_DETECTED,
        ),
        (
            AssessmentStatus.NO_ISSUES_DETECTED,
            AssessmentStatus.INSUFFICIENT_INFORMATION,
            AssessmentStatus.INSUFFICIENT_INFORMATION,
        ),
        (
            AssessmentStatus.NO_ISSUES_DETECTED,
            AssessmentStatus.NOT_ASSESSED,
            AssessmentStatus.NOT_ASSESSED,
        ),
        (
            AssessmentStatus.NOT_APPLICABLE,
            AssessmentStatus.NOT_APPLICABLE,
            AssessmentStatus.NOT_APPLICABLE,
        ),
    ],
)
def test_merge_statuses(first, second, expected):

    assessments = [
        CategoryAssessment(
            category=AssessmentCategory.COMPLETENESS,
            status=status,
        )
        for status in (first, second)
    ]

    result = merge_assessments(assessments)

    assert result.status == expected


def test_merge_empty_assessments():

    with pytest.raises(ValueError):

        merge_assessments([])


def test_merge_different_categories():

    with pytest.raises(ValueError):

        merge_assessments([
            CategoryAssessment(
                category=AssessmentCategory.COMPLETENESS,
            ),
            CategoryAssessment(
                category=AssessmentCategory.CONSISTENCY,
            ),
        ])


def test_merge_unique_block_ids():

    result = merge_assessments([
        CategoryAssessment(
            category=AssessmentCategory.COMPLETENESS,
            assessed_block_ids=["BLOCK-0001"],
        ),
        CategoryAssessment(
            category=AssessmentCategory.COMPLETENESS,
            assessed_block_ids=[
                "BLOCK-0001",
                "BLOCK-0002",
            ],
        ),
    ])

    assert result.assessed_block_ids == [
        "BLOCK-0001",
        "BLOCK-0002",
    ]


# --- REPORT GENERATION ---


def test_report_model(manuscript, journal_config):

    report = DeterministicScreeningEngine().run(
        manuscript,
        journal_config,
    )

    assert isinstance(report, ScreeningReport)

    assert report.manuscript_id == (
        manuscript.manuscript_id
    )


def test_all_categories_present(
    manuscript,
    journal_config,
):

    report = DeterministicScreeningEngine().run(
        manuscript,
        journal_config,
    )

    assert len(report.assessments) == 5

    assert {
        assessment.category
        for assessment in report.assessments
    } == set(AssessmentCategory)


@pytest.mark.parametrize(
    "category",
    [
        AssessmentCategory.SCOPE,
        AssessmentCategory.METHODOLOGY,
        AssessmentCategory.STATISTICS,
    ],
)
def test_scientific_categories_not_assessed(
    manuscript,
    journal_config,
    category,
):

    report = DeterministicScreeningEngine().run(
        manuscript,
        journal_config,
    )

    assessment = get_assessment(report, category)

    assert assessment.status == (
        AssessmentStatus.NOT_ASSESSED
    )

    assert assessment.findings == []


def test_complete_manuscript(
    manuscript,
    journal_config,
):

    report = DeterministicScreeningEngine().run(
        manuscript,
        journal_config,
    )

    assert report.total_findings == 0


def test_merged_findings(
    manuscript,
    journal_config,
):

    manuscript.keywords = ["ICP-MS"]

    manuscript.sections.pop("methods")

    journal_config = JournalConfig.model_validate({
        **journal_config.model_dump(), "max_title_words": 2,
    })

    report = DeterministicScreeningEngine().run(
        manuscript,
        journal_config,
    )

    completeness = get_assessment(
        report,
        AssessmentCategory.COMPLETENESS,
    )

    ids = {
        finding.finding_id
        for finding in completeness.findings
    }

    assert {
        "COMP-006-METHODS",
        "FORM-001",
        "FORM-002",
    }.issubset(ids)

    assert completeness.status == (
        AssessmentStatus.ISSUES_DETECTED
    )


def test_report_requires_human_verification(
    manuscript,
    journal_config,
):

    report = DeterministicScreeningEngine().run(
        manuscript,
        journal_config,
    )

    assert report.human_verification_required is True


def test_report_serialization(
    manuscript,
    journal_config,
):

    report = DeterministicScreeningEngine().run(
        manuscript,
        journal_config,
    )

    restored = ScreeningReport.model_validate_json(
        report.model_dump_json()
    )

    assert restored == report


def test_unique_report_ids(
    manuscript,
    journal_config,
):

    engine = DeterministicScreeningEngine()

    first = engine.run(manuscript, journal_config)
    second = engine.run(manuscript, journal_config)

    assert first.report_id != second.report_id


# --- PIPELINE INTEGRATION ---


def test_complete_screening_pipeline(
    document_path,
    demo_request,
    journal_config,
):

    result = ScreeningPipeline().run(
        document_path,
        demo_request,
        journal_config,
    )

    assert result.status == PipelineStatus.COMPLETED

    assert result.report is not None

    assert result.ingestion.policy_decision.authorized

    assert result.report.manuscript_id == (
        result.ingestion.manuscript.manuscript_id
    )


def test_denied_request_does_not_run_screening(
    monkeypatch,
    journal_config,
):

    engine = Mock()

    monkeypatch.setattr(
        "src.editorial_pipeline.screening_pipeline"
        ".DeterministicScreeningEngine",
        engine,
    )

    request = ProcessingRequest(
        classification="confidential",
        mode="demo",
    )

    result = ScreeningPipeline().run(
        "unread_document.docx",
        request,
        journal_config,
    )

    assert result.status == PipelineStatus.DENIED
    assert result.report is None

    engine.assert_not_called()


def test_failed_ingestion_does_not_run_screening(
    monkeypatch,
    tmp_path,
    demo_request,
    journal_config,
):

    engine = Mock()

    monkeypatch.setattr(
        "src.editorial_pipeline.screening_pipeline"
        ".DeterministicScreeningEngine",
        engine,
    )

    result = ScreeningPipeline().run(
        tmp_path / "missing.docx",
        demo_request,
        journal_config,
    )

    assert result.status == PipelineStatus.FAILED
    assert result.report is None

    engine.assert_not_called()


def test_screening_error_is_sanitized(
    monkeypatch,
    document_path,
    demo_request,
    journal_config,
    caplog,
):

    secret = "CONFIDENTIAL_ERROR_MARKER"

    engine = Mock()

    engine.return_value.run.side_effect = (
        RuntimeError(secret)
    )

    monkeypatch.setattr(
        "src.editorial_pipeline.screening_pipeline"
        ".DeterministicScreeningEngine",
        engine,
    )

    result = ScreeningPipeline().run(
        document_path,
        demo_request,
        journal_config,
    )

    assert result.status == PipelineStatus.FAILED
    assert result.report is None

    assert secret not in caplog.text
    assert secret not in result.error


def test_demo_external_transfer_remains_disabled(
    document_path,
    demo_request,
    journal_config,
):

    result = ScreeningPipeline().run(
        document_path,
        demo_request,
        journal_config,
    )

    assert result.status == PipelineStatus.COMPLETED

    assert (
        result.ingestion.policy_decision
        .external_transfer_allowed is False
    )
