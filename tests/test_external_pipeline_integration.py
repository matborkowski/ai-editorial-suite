"""Offline end-to-end tests for the explicit external methodology route."""

from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from src.editorial_pipeline.privacy_models import (
    DataClassification,
    ProcessingRequest,
)
from src.editorial_pipeline.screening.budget_controller import (
    BudgetConfig,
    BudgetController,
    TokenPrice,
)
from src.editorial_pipeline.screening.external_methodology import (
    ExternalMethodologyService,
)
from src.editorial_pipeline.screening.llm_models import (
    LLMAssessmentResponse,
    LLMFinding,
    LLMSourceReference,
)
from src.editorial_pipeline.screening.llm_provider import FakeLLMProvider
from src.editorial_pipeline.screening.llm_provider_openai import OpenAIProvider
from src.editorial_pipeline.screening.llm_request import (
    PROMPT_VERSION,
    RESPONSE_SCHEMA_VERSION,
)
from src.editorial_pipeline.screening.provider_registry import (
    ProviderApproval,
    ProviderRegistry,
)
from src.editorial_pipeline.screening_models import (
    AssessmentCategory,
    AssessmentStatus,
    BlockType,
    EvidenceStatus,
    JournalConfig,
    LLMProvenance,
    ManuscriptData,
    Severity,
    TextBlock,
)
from src.editorial_pipeline.screening_pipeline import (
    MethodologyErrorCode,
    ScreeningPipeline,
)
from src.editorial_pipeline.secure_pipeline import PipelineStatus
from tests.sdk_stub import install_raw_response

PARSER = "src.editorial_pipeline.secure_pipeline.extract_manuscript"


def methodology(report):
    return next(
        item
        for item in report.assessments
        if item.category == AssessmentCategory.METHODOLOGY
    )


@pytest.fixture
def env(tmp_path, monkeypatch):
    manuscript = ManuscriptData(
        manuscript_id="SYNTHETIC",
        title="Synthetic study",
        text_blocks=[
            TextBlock(
                block_id="B1",
                text="Three injections of one sample.",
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
                text="EXCLUDED_FUNDING_MARKER",
                section="funding",
                block_type=BlockType.PARAGRAPH,
            ),
        ],
    )
    monkeypatch.setattr(PARSER, lambda path: manuscript)
    response = LLMAssessmentResponse(
        status=AssessmentStatus.ISSUES_DETECTED,
        assessed_block_ids=("B1", "B2"),
        findings=(
            LLMFinding(
                severity=Severity.MAJOR,
                title="Potential pseudoreplication",
                description="Technical repeats do not establish independent replication.",
                recommended_action="Clarify the experimental unit.",
                source_references=(
                    LLMSourceReference(
                        block_id="B1",
                        start_offset=0,
                        end_offset=16,
                        rationale="The passage describes technical repeats.",
                    ),
                ),
            ),
        ),
    )
    client = Mock()
    install_raw_response(client.responses)
    client.responses.parse.return_value = SimpleNamespace(
        status="completed",
        output_parsed=response,
        model="test-model-snapshot",
        id="resp_pipeline_test",
        service_tier="default",
        usage=SimpleNamespace(input_tokens=1000, output_tokens=500),
    )
    budget = BudgetController(
        tmp_path / "ledger.sqlite3",
        BudgetConfig(
            limit_pln=Decimal("100"),
            usd_to_pln=Decimal("4"),
            price=TokenPrice(Decimal("2"), Decimal("10")),
        ),
    )
    service = ExternalMethodologyService(
        provider=OpenAIProvider(model_id="test-model", client=client),
        registry=ProviderRegistry(
            approvals=(
                ProviderApproval(
                    provider_id="openai",
                    model_id="test-model",
                    allowed_classifications=(DataClassification.SYNTHETIC,),
                ),
            )
        ),
        budget=budget,
        input_token_bound=20000,
    )
    return SimpleNamespace(
        manuscript=manuscript,
        response=response,
        client=client,
        budget=budget,
        service=service,
        pipeline=ScreeningPipeline(external_methodology_service=service),
        request=ProcessingRequest(
            classification="synthetic",
            mode="api",
            processing_authorized=True,
            provider_approved=True,
        ),
        config=JournalConfig(journal_name="Synthetic", external_ai_allowed=True),
    )


def run(env):
    return env.pipeline.run("synthetic.docx", env.request, env.config)


def test_external_success_preserves_rules_and_records_provenance(env):
    baseline = ScreeningPipeline().run("synthetic.docx", env.request, env.config)
    result = run(env)
    assert result.status == PipelineStatus.COMPLETED
    assert result.report.provenance == baseline.report.provenance
    assert result.report.total_findings == baseline.report.total_findings + 1
    for item in baseline.report.assessments:
        if item.category != AssessmentCategory.METHODOLOGY:
            assert item in result.report.assessments
    assessment = methodology(result.report)
    assert assessment.findings[0].source_references[0].status == EvidenceStatus.VERIFIED
    provenance = assessment.provenance
    assert isinstance(provenance, LLMProvenance)
    assert provenance.method == "llm"
    assert provenance.provider_id == "openai"
    assert provenance.model_id == "test-model"
    assert provenance.execution.resolved_model_id == "test-model-snapshot"
    assert provenance.execution.response_id == "resp_pipeline_test"
    assert provenance.prompt_version == PROMPT_VERSION
    assert provenance.response_schema_version == RESPONSE_SCHEMA_VERSION
    assert provenance.supplied_block_count == provenance.assessed_block_count == 2
    assert provenance.input_tokens == 1000
    assert provenance.output_tokens == 500
    assert (
        provenance.estimated_cost_pln == env.budget.committed_pln == Decimal("0.028000")
    )
    summary = result.to_summary().model_dump()
    assert "execution" not in summary
    assert "resp_pipeline_test" not in str(summary)
    assert summary["methodology_llm"] is True
    assert "methodology_simulated" not in summary
    assert summary["estimated_cost_pln"] == Decimal("0.028000")
    assert result.report.human_verification_required
    env.client.responses.parse.assert_called_once()
    assert "EXCLUDED_FUNDING_MARKER" not in str(env.client.responses.parse.call_args)


def test_default_pipeline_does_not_invoke_external_provider(env):
    result = ScreeningPipeline().run("synthetic.docx", env.request, env.config)
    assert result.status == PipelineStatus.COMPLETED
    assert methodology(result.report).provenance is None
    env.client.responses.parse.assert_not_called()
    assert env.budget.committed_pln == 0


def test_cannot_select_both_modes(env):
    with pytest.raises(ValueError):
        ScreeningPipeline(
            methodology_provider=FakeLLMProvider(env.response),
            external_methodology_service=env.service,
        )


def test_denied_ingestion_prevents_provider_call(env, monkeypatch):
    def forbidden_parser(path):
        pytest.fail("Denied ingestion must not read the file")

    monkeypatch.setattr(PARSER, forbidden_parser)
    env.config = JournalConfig(journal_name="Denied")
    result = run(env)
    assert result.status == PipelineStatus.DENIED
    assert result.report is None
    env.client.responses.parse.assert_not_called()
    assert env.budget.committed_pln == 0


@pytest.mark.parametrize("classification", ["public", "confidential"])
def test_non_synthetic_external_transfer_denied(env, classification):
    env.request = env.request.model_copy(update={"classification": classification})
    result = run(env)
    assert result.status == PipelineStatus.PARTIAL
    assert result.methodology_error_code == MethodologyErrorCode.AUTHORIZATION_DENIED
    assert methodology(result.report).status == AssessmentStatus.NOT_ASSESSED
    env.client.responses.parse.assert_not_called()
    assert env.budget.committed_pln == 0


def test_budget_denial_preserves_rules(env):
    baseline = ScreeningPipeline().run("synthetic.docx", env.request, env.config)
    env.budget.reserve(input_tokens=12500000, output_tokens=0)
    result = run(env)
    assert result.status == PipelineStatus.PARTIAL
    assert result.methodology_error_code == MethodologyErrorCode.BUDGET_DENIED
    assert result.report.total_findings == baseline.report.total_findings
    assert methodology(result.report).provenance is None
    env.client.responses.parse.assert_not_called()


def test_transport_failure_preserves_rules_and_reservation(env, caplog):
    baseline = ScreeningPipeline().run("synthetic.docx", env.request, env.config)
    env.client.responses.parse.side_effect = RuntimeError("PRIVATE_ERROR_MARKER")
    result = run(env)
    assert result.status == PipelineStatus.PARTIAL
    assert result.methodology_error_code == MethodologyErrorCode.PROVIDER_FAILURE
    assert result.report.total_findings == baseline.report.total_findings
    assert methodology(result.report).provenance is None
    assert "PRIVATE_ERROR_MARKER" not in caplog.text
    assert "PRIVATE_ERROR_MARKER" not in result.model_dump_json()
    assert env.budget.committed_pln == Decimal("0.323840")


@pytest.mark.parametrize(
    ("assessed", "expected"),
    [
        (("B1",), AssessmentStatus.INSUFFICIENT_INFORMATION),
        (("B1", "B2"), AssessmentStatus.NO_ISSUES_DETECTED),
    ],
)
def test_no_issues_requires_full_coverage(env, assessed, expected):
    env.client.responses.parse.return_value.output_parsed = LLMAssessmentResponse(
        status=AssessmentStatus.NO_ISSUES_DETECTED,
        assessed_block_ids=assessed,
    )
    result = run(env)
    assert result.status == PipelineStatus.COMPLETED
    assert methodology(result.report).status == expected


def test_empty_coverage_cannot_claim_no_issues(env):
    env.client.responses.parse.return_value.output_parsed = LLMAssessmentResponse(
        status=AssessmentStatus.NO_ISSUES_DETECTED,
    )
    result = run(env)
    assert result.status == PipelineStatus.PARTIAL
    assert result.methodology_error_code == MethodologyErrorCode.INVALID_RESPONSE
    assert env.budget.committed_pln == Decimal("0.028000")


def test_unknown_source_is_rejected_after_billing(env):
    env.client.responses.parse.return_value.output_parsed = LLMAssessmentResponse(
        status=AssessmentStatus.NO_ISSUES_DETECTED,
        assessed_block_ids=("B3",),
    )
    result = run(env)
    assert result.status == PipelineStatus.PARTIAL
    assert methodology(result.report).status == AssessmentStatus.NOT_ASSESSED
    assert methodology(result.report).provenance is None
    assert env.budget.committed_pln == Decimal("0.028000")
