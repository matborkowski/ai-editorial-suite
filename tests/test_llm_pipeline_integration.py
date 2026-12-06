import logging

import pytest
from docx import Document

from src.editorial_pipeline.privacy_models import ProcessingRequest
from src.editorial_pipeline.screening.llm_models import (
    LLMAssessmentResponse,
    LLMFinding,
    LLMSourceReference,
)
from src.editorial_pipeline.screening.llm_provider import FakeLLMProvider
from src.editorial_pipeline.screening.llm_request import (
    PROMPT_VERSION,
    RESPONSE_SCHEMA_VERSION,
)
from src.editorial_pipeline.screening_models import (
    AssessmentCategory,
    AssessmentStatus,
    BlockType,
    EvidenceStatus,
    JournalConfig,
    ManuscriptData,
    Severity,
    TextBlock,
)
from src.editorial_pipeline.screening_pipeline import (
    MethodologyErrorCode,
    ScreeningPipeline,
)
from src.editorial_pipeline.secure_pipeline import PipelineStatus
from src.ingestion.docx_parser_v2 import extract_manuscript

PARSER = "src.editorial_pipeline.secure_pipeline.extract_manuscript"


@pytest.fixture
def config():
    return JournalConfig(journal_name="Synthetic Journal")


@pytest.fixture
def request_demo():
    return ProcessingRequest(classification="synthetic")


@pytest.fixture
def manuscript(monkeypatch):
    result = ManuscriptData(
        manuscript_id="MS-SYNTHETIC",
        title="Synthetic study",
        text_blocks=[
            TextBlock(
                block_id="B1",
                text="Synthetic instrument settings.",
                section="methods",
                block_type=BlockType.PARAGRAPH,
            ),
            TextBlock(
                block_id="B2",
                text="Synthetic results.",
                section="results",
                block_type=BlockType.PARAGRAPH,
            ),
            TextBlock(
                block_id="B3",
                text="Excluded funding statement.",
                section="funding",
                block_type=BlockType.PARAGRAPH,
            ),
        ],
    )
    monkeypatch.setattr(PARSER, lambda path: result)
    return result


def make_response(block_id="B1"):
    return LLMAssessmentResponse(
        status=AssessmentStatus.ISSUES_DETECTED,
        assessed_block_ids=(block_id,),
        findings=(
            LLMFinding(
                severity=Severity.MAJOR,
                title="Synthetic finding",
                description="Additional methodological details are needed.",
                recommended_action="Clarify the procedure.",
                source_references=(
                    LLMSourceReference(
                        block_id=block_id,
                        start_offset=0,
                        end_offset=9,
                        rationale="The supplied passage needs further details.",
                    ),
                ),
            ),
        ),
    )


def methodology(report):
    return next(
        item
        for item in report.assessments
        if item.category == AssessmentCategory.METHODOLOGY
    )


def test_default_pipeline_remains_deterministic(manuscript, request_demo, config):
    result = ScreeningPipeline().run("synthetic.docx", request_demo, config)

    assert result.status == PipelineStatus.COMPLETED
    assert methodology(result.report).status == AssessmentStatus.NOT_ASSESSED
    assert methodology(result.report).provenance is None
    assert "methodology_simulated" not in result.to_summary().model_dump()


def test_combined_report_preserves_rules_and_verifies_sources(
    manuscript, request_demo, config
):
    baseline = ScreeningPipeline().run("synthetic.docx", request_demo, config)
    provider = FakeLLMProvider(make_response())
    result = ScreeningPipeline(methodology_provider=provider).run(
        "synthetic.docx", request_demo, config
    )

    assert result.status == PipelineStatus.COMPLETED
    assert result.report.total_findings == baseline.report.total_findings + 1
    assert result.report.provenance == baseline.report.provenance
    for item in baseline.report.assessments:
        if item.category != AssessmentCategory.METHODOLOGY:
            assert item in result.report.assessments
    finding = methodology(result.report).findings[0]
    assert finding.source_references[0].status == EvidenceStatus.VERIFIED
    assert not finding.evidence
    assert provider.call_count == 1
    assert [item.block_id for item in provider.last_request.source_data.blocks] == [
        "B1",
        "B2",
    ]
    assert "Simulated assessment" in methodology(result.report).summary
    assert "not scientific review" in " ".join(result.report.limitations)
    assert result.to_summary().total_findings == result.report.total_findings
    provenance = methodology(result.report).provenance
    assert provenance.method == "simulated"
    assert provenance.provider_id == "fake"
    assert provenance.model_id == "predefined-response"
    assert provenance.prompt_version == PROMPT_VERSION
    assert provenance.response_schema_version == RESPONSE_SCHEMA_VERSION
    assert provenance.supplied_block_count == 2
    assert provenance.assessed_block_count == 1
    assert "subset" in " ".join(methodology(result.report).limitations)
    summary = result.to_summary().model_dump()
    assert summary["methodology_simulated"] is True
    assert summary["supplied_block_count"] == 2
    assert summary["assessed_block_count"] == 1
    assert "source_data" not in summary


def test_real_synthetic_docx_reaches_fake_provider(tmp_path, request_demo, config):
    path = tmp_path / "synthetic.docx"
    doc = Document()
    doc.add_heading("Synthetic study", level=0)
    doc.add_heading("Materials and Methods", level=1)
    doc.add_paragraph("Synthetic instrument settings.")
    doc.save(path)
    extracted = extract_manuscript(path)
    block_id = next(
        item.block_id
        for item in extracted.text_blocks
        if item.text == "Synthetic instrument settings."
    )
    provider = FakeLLMProvider(make_response(block_id))
    result = ScreeningPipeline(methodology_provider=provider).run(
        path, request_demo, config
    )
    assert result.status == PipelineStatus.COMPLETED
    assert methodology(result.report).findings[0].source_references[0].status == (
        EvidenceStatus.VERIFIED
    )


def test_denied_ingestion_never_calls_provider(monkeypatch, config):
    def forbidden_parser(path):
        pytest.fail("Unauthorized parser invocation")

    monkeypatch.setattr(PARSER, forbidden_parser)
    provider = FakeLLMProvider(make_response())
    result = ScreeningPipeline(methodology_provider=provider).run(
        "synthetic.docx", ProcessingRequest(), config
    )

    assert result.status == PipelineStatus.DENIED
    assert provider.call_count == 0
    assert result.report is None


def test_public_demo_rules_survive_provider_denial(manuscript, config):
    provider = FakeLLMProvider(make_response())
    request = ProcessingRequest(classification="public", processing_authorized=True)
    result = ScreeningPipeline(methodology_provider=provider).run(
        "synthetic.docx", request, config
    )

    assert result.status == PipelineStatus.PARTIAL
    assert methodology(result.report).status == AssessmentStatus.NOT_ASSESSED
    assert provider.call_count == 0
    assert result.methodology_error_code == MethodologyErrorCode.AUTHORIZATION_DENIED
    assert result.to_summary().total_findings == result.report.total_findings


@pytest.mark.parametrize("block_id", ["B3", "B999"])
def test_unsupplied_reference_rejects_assessment(
    manuscript, request_demo, config, block_id
):
    provider = FakeLLMProvider(make_response(block_id))
    result = ScreeningPipeline(methodology_provider=provider).run(
        "synthetic.docx", request_demo, config
    )

    assert result.status == PipelineStatus.PARTIAL
    assert not methodology(result.report).findings


def test_reference_must_belong_to_assessed_blocks(manuscript, request_demo, config):
    response = make_response().model_copy(update={"assessed_block_ids": ("B2",)})
    result = ScreeningPipeline(methodology_provider=FakeLLMProvider(response)).run(
        "synthetic.docx", request_demo, config
    )
    assert result.status == PipelineStatus.PARTIAL


def test_unchecked_nested_response_is_revalidated(manuscript, request_demo, config):
    response = make_response()
    finding = response.findings[0]
    reference = finding.source_references[0].model_copy(update={"start_offset": -1})
    invalid = finding.model_copy(update={"source_references": (reference,)})
    response = response.model_copy(update={"findings": (invalid,)})
    result = ScreeningPipeline(methodology_provider=FakeLLMProvider(response)).run(
        "synthetic.docx", request_demo, config
    )
    assert result.status == PipelineStatus.PARTIAL
    assert not methodology(result.report).findings


def test_provider_failure_preserves_rules_and_sanitizes_error(
    manuscript, request_demo, config, monkeypatch, caplog
):
    baseline = ScreeningPipeline().run("synthetic.docx", request_demo, config)

    def fail(*args):
        raise RuntimeError("SECRET_PROVIDER_EXCEPTION")

    monkeypatch.setattr(FakeLLMProvider, "assess_methodology", fail)
    provider = FakeLLMProvider(make_response())
    with caplog.at_level(logging.WARNING):
        result = ScreeningPipeline(methodology_provider=provider).run(
            "synthetic.docx", request_demo, config
        )

    assert result.status == PipelineStatus.PARTIAL
    assert result.report.total_findings == baseline.report.total_findings
    assert result.to_summary().total_findings == baseline.report.total_findings
    assert result.to_summary().status == PipelineStatus.PARTIAL
    assert methodology(result.report).status == AssessmentStatus.NOT_ASSESSED
    assert result.methodology_error_code == MethodologyErrorCode.PROVIDER_FAILURE
    assert "SECRET_PROVIDER_EXCEPTION" not in caplog.text
    assert "SECRET_PROVIDER_EXCEPTION" not in str(result.error)
    assert methodology(result.report).provenance is None
    assert "methodology_simulated" not in result.to_summary().model_dump()


def test_empty_assessed_ids_cannot_claim_no_issues(manuscript, request_demo, config):
    provider = FakeLLMProvider(
        LLMAssessmentResponse(status=AssessmentStatus.NO_ISSUES_DETECTED)
    )
    result = ScreeningPipeline(methodology_provider=provider).run(
        "synthetic.docx", request_demo, config
    )
    assert result.status == PipelineStatus.PARTIAL


def test_empty_context_does_not_invoke_provider(manuscript, request_demo, config):
    manuscript.text_blocks = [manuscript.text_blocks[-1]]
    provider = FakeLLMProvider(make_response())
    result = ScreeningPipeline(methodology_provider=provider).run(
        "synthetic.docx", request_demo, config
    )

    assert result.status == PipelineStatus.PARTIAL
    assert result.methodology_error_code == MethodologyErrorCode.INVALID_CONTEXT
    assert provider.call_count == 0


def test_copied_source_rejects_simulation_and_preserves_rules(
    manuscript, request_demo, config, caplog
):
    source = (
        "Synthetic specimens were prepared independently from multiple batches "
        "before measurements were obtained under controlled temperature conditions."
    )
    manuscript.text_blocks[0].text = source
    baseline = ScreeningPipeline().run("synthetic.docx", request_demo, config)
    response = make_response().model_copy(update={"summary": source.upper()})
    provider = FakeLLMProvider(response)
    with caplog.at_level(logging.WARNING):
        result = ScreeningPipeline(methodology_provider=provider).run(
            "synthetic.docx", request_demo, config
        )

    assert result.status == PipelineStatus.PARTIAL
    assert provider.call_count == 1
    assert methodology(result.report).status == AssessmentStatus.NOT_ASSESSED
    assert methodology(result.report).provenance is None
    assert result.report.total_findings == baseline.report.total_findings
    assert result.methodology_error_code == MethodologyErrorCode.OUTPUT_REJECTED
    assert source.upper() not in result.report.model_dump_json()
    assert source.upper() not in caplog.text
    assert source.upper() not in str(result.error)
    assert "methodology_simulated" not in result.to_summary().model_dump()


@pytest.mark.parametrize(
    "assessed, expected",
    [
        (("B1",), AssessmentStatus.INSUFFICIENT_INFORMATION),
        (("B1", "B2"), AssessmentStatus.NO_ISSUES_DETECTED),
    ],
)
def test_no_issues_requires_full_coverage(
    manuscript, request_demo, config, assessed, expected
):
    response = LLMAssessmentResponse(
        status=AssessmentStatus.NO_ISSUES_DETECTED,
        assessed_block_ids=assessed,
        summary="No issues detected.",
    )
    result = ScreeningPipeline(methodology_provider=FakeLLMProvider(response)).run(
        "synthetic.docx", request_demo, config
    )
    assert result.status == PipelineStatus.COMPLETED
    assert methodology(result.report).status == expected
    assert result.to_summary().assessed_block_count == len(assessed)
    assert result.to_summary().supplied_block_count == 2
    if len(assessed) == 1:
        assert "incomplete source coverage" in methodology(result.report).summary


@pytest.mark.parametrize(
    "kind, expected_status",
    [
        ("observed_issue", PipelineStatus.PARTIAL),
        ("missing_information", PipelineStatus.COMPLETED),
    ],
)
def test_unreferenced_finding_requires_missing_information_kind(
    manuscript, request_demo, config, kind, expected_status
):
    response = make_response()
    finding = response.findings[0].model_copy(
        update={"source_references": (), "finding_kind": kind}
    )
    response = response.model_copy(update={"findings": (finding,)})
    result = ScreeningPipeline(methodology_provider=FakeLLMProvider(response)).run(
        "synthetic.docx", request_demo, config
    )
    assert result.status == expected_status
    if kind == "missing_information":
        assert methodology(result.report).findings[0].finding_kind == kind
        assert result.methodology_error_code is None
    else:
        assert result.methodology_error_code == MethodologyErrorCode.INVALID_RESPONSE
        assert not methodology(result.report).findings
