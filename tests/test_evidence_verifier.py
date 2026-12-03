import pytest

from examples.demo_deterministic import create_synthetic_manuscript
from src.editorial_pipeline.journal_config import load_journal_config
from src.editorial_pipeline.privacy_models import ProcessingRequest
from src.editorial_pipeline.screening.evidence_verifier import EvidenceVerifier
from src.editorial_pipeline.screening_models import (
    CategoryAssessment,
    Evidence,
    EvidenceStatus,
    Finding,
    ManuscriptData,
    ScreeningReport,
    TextBlock,
)
from src.editorial_pipeline.screening_pipeline import ScreeningPipeline
from src.editorial_pipeline.secure_pipeline import PipelineStatus


@pytest.fixture
def manuscript():
    return ManuscriptData(
        manuscript_id="synthetic",
        text_blocks=[
            TextBlock(block_id="B1", text="Recovery was 82%. RSD was 12.5%."),
            TextBlock(block_id="B2", text="Sample A | 84\nSample B | 82"),
        ],
    )


@pytest.mark.parametrize(
    "block_id,quote,expected",
    [
        ("B1", "Recovery was 82%. RSD was 12.5%.", EvidenceStatus.VERIFIED),
        ("B1", "Recovery was 82%", EvidenceStatus.VERIFIED),
        ("B1", "Recovery was 99%", EvidenceStatus.NOT_FOUND),
        ("B1", "RSD was 1.25%", EvidenceStatus.NOT_FOUND),
        ("B1", "recovery was 82%", EvidenceStatus.NOT_FOUND),
        ("B1", "Recovery  was 82%", EvidenceStatus.NOT_FOUND),
        ("B1", "Recovery was 82!", EvidenceStatus.NOT_FOUND),
        ("B1", "   ", EvidenceStatus.NOT_FOUND),
        ("missing", "Recovery was 82%", EvidenceStatus.NOT_FOUND),
        ("B2", "Recovery was 82%", EvidenceStatus.NOT_FOUND),
        ("B2", "84\nSample B", EvidenceStatus.VERIFIED),
        ("B2", "Sample A | 84", EvidenceStatus.VERIFIED),
    ],
)
def test_literal_matching(manuscript, block_id, quote, expected):
    evidence = Evidence(block_id=block_id, quote=quote)
    result = EvidenceVerifier(manuscript).verify_evidence(evidence)
    assert result.status == expected
    assert result.quote == quote
    assert result.block_id == block_id
    assert evidence.status == EvidenceStatus.NOT_VERIFIED


@pytest.mark.parametrize("status", list(EvidenceStatus))
def test_incoming_status_is_never_trusted(manuscript, status):
    verifier = EvidenceVerifier(manuscript)
    assert (
        verifier.verify_evidence(
            Evidence(block_id="B1", quote="invented", status=status)
        ).status
        == EvidenceStatus.NOT_FOUND
    )
    assert (
        verifier.verify_evidence(
            Evidence(block_id="B1", quote="82%", status=status)
        ).status
        == EvidenceStatus.VERIFIED
    )


def make_report(evidence, manuscript_id="synthetic"):
    return ScreeningReport(
        report_id="R1",
        manuscript_id=manuscript_id,
        assessments=[
            CategoryAssessment(
                category="consistency",
                status="issues_detected",
                findings=[
                    Finding(
                        finding_id="F1",
                        category="consistency",
                        severity="major",
                        title="Potential issue",
                        description="Check source",
                        recommended_action="Human review",
                        evidence=evidence,
                    )
                ],
            )
        ],
    )


def test_report_preserves_findings_and_original(manuscript):
    report = make_report(
        [
            Evidence(block_id="B1", quote="82%"),
            Evidence(block_id="B1", quote="99%", status="verified"),
        ]
    )
    verifier = EvidenceVerifier(manuscript)
    result = verifier.verify_report(report)
    items = result.assessments[0].findings[0].evidence
    assert [item.status for item in items] == [
        EvidenceStatus.VERIFIED,
        EvidenceStatus.NOT_FOUND,
    ]
    assert (
        report.assessments[0].findings[0].evidence[1].status == EvidenceStatus.VERIFIED
    )
    assert result.total_findings == report.total_findings
    assert result.human_verification_required
    assert any("could not be verified" in item for item in result.limitations)
    assert verifier.verify_report(result) == result


def test_absence_finding_remains_without_quotes(manuscript):
    result = EvidenceVerifier(manuscript).verify_report(make_report([]))
    assert result.assessments[0].findings[0].evidence == []
    assert any("without evidence" in item for item in result.limitations)


def test_wrong_manuscript_rejected(manuscript):
    with pytest.raises(ValueError, match="identifiers"):
        EvidenceVerifier(manuscript).verify_report(make_report([], "different"))


def test_duplicate_blocks_rejected(manuscript):
    manuscript.text_blocks.append(manuscript.text_blocks[0])
    with pytest.raises(ValueError, match="Duplicate"):
        EvidenceVerifier(manuscript)


def test_pipeline_demo_evidence(tmp_path):
    path = tmp_path / "synthetic.docx"
    create_synthetic_manuscript(path)
    result = ScreeningPipeline().run(
        path,
        ProcessingRequest(classification="synthetic", mode="demo"),
        load_journal_config(),
    )
    assert result.status == PipelineStatus.COMPLETED
    assert result.report.total_findings == 10
    findings = [f for a in result.report.assessments for f in a.findings]
    evidence = [e for f in findings for e in f.evidence]
    assert evidence
    assert all(e.status == EvidenceStatus.VERIFIED for e in evidence)
    assert sum(not f.evidence for f in findings) == 3


def test_pipeline_fails_closed_on_verifier_error(tmp_path, monkeypatch):
    path = tmp_path / "synthetic.docx"
    create_synthetic_manuscript(path)

    def fail(*args):
        raise RuntimeError("sensitive source content")

    monkeypatch.setattr(EvidenceVerifier, "verify_report", fail)
    result = ScreeningPipeline().run(
        path,
        ProcessingRequest(classification="synthetic", mode="demo"),
        load_journal_config(),
    )
    assert result.status == PipelineStatus.FAILED
    assert result.report is None
    assert result.error == "Evidence verification failed"


def test_source_references_are_verified_by_offsets_without_quotes(manuscript):
    from src.editorial_pipeline.screening_models import SourceReference

    report = ScreeningReport(
        report_id="R-SOURCE-1",
        manuscript_id="synthetic",
        assessments=[
            CategoryAssessment(
                category="methodology",
                status="issues_detected",
                findings=[
                    Finding(
                        finding_id="F-SOURCE-1",
                        category="methodology",
                        severity="minor",
                        title="Potential methods issue",
                        description="The method description needs clarification.",
                        recommended_action="Add the missing method details.",
                        source_references=[
                            SourceReference(
                                block_id="B1",
                                start_offset=0,
                                end_offset=17,
                                rationale="This span contains the recovery result.",
                            ),
                            SourceReference(
                                block_id="B1",
                                start_offset=0,
                                end_offset=999,
                                rationale="Invalid range.",
                            ),
                        ],
                    )
                ],
            )
        ],
    )

    result = EvidenceVerifier(manuscript).verify_report(report)
    references = result.assessments[0].findings[0].source_references

    assert [item.status for item in references] == [
        EvidenceStatus.VERIFIED,
        EvidenceStatus.NOT_FOUND,
    ]
    assert all(not hasattr(item, "quote") for item in references)
