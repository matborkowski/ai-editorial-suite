"""P2 regression tests: evidence, numbering, provenance and aggregate output."""

import pytest
from docx import Document

from src.editorial_pipeline.privacy_models import ProcessingRequest
from src.editorial_pipeline.screening.completeness import collect_section_evidence
from src.editorial_pipeline.screening.consistency import (
    check_consistency,
    extract_reference_numbers,
)
from src.editorial_pipeline.screening.deterministic_engine import (
    DETERMINISTIC_ENGINE_VERSION,
    DeterministicScreeningEngine,
    journal_config_digest,
)
from src.editorial_pipeline.screening.formal_requirements import (
    check_formal_requirements,
)
from src.editorial_pipeline.screening_models import (
    BlockType,
    EvidenceStatus,
    JournalConfig,
    ManuscriptData,
    TextBlock,
)
from src.editorial_pipeline.screening_pipeline import ScreeningPipeline
from src.editorial_pipeline.secure_pipeline import PipelineStatus
from src.ingestion.block_classifier import classify_paragraph


@pytest.mark.parametrize(
    "text,kind",
    [
        ("Fig.1:Calibration", BlockType.FIGURE_CAPTION),
        ("Table 1:Recovery", BlockType.TABLE_CAPTION),
        ("Figure 1—Chromatogram", BlockType.FIGURE_CAPTION),
        ("Figure1: unrelated", BlockType.PARAGRAPH),
        ("Table 1.2. Results", BlockType.PARAGRAPH),
    ],
)
def test_caption_variants(text, kind):
    assert classify_paragraph(text, "Normal") == kind


@pytest.mark.parametrize(
    "sequence,expected",
    [
        ("1 & 2", {1, 2}),
        ("1, 2 & 3", {1, 2, 3}),
        ("9" * 5000, set()),
        ("1-" + "9" * 5000, set()),
    ],
)
def test_reference_number_variants(sequence, expected):
    assert extract_reference_numbers(sequence) == expected


def test_compact_figure_references():
    config = JournalConfig(journal_name="Synthetic")
    manuscript = ManuscriptData(
        manuscript_id="MS",
        text_blocks=[
            TextBlock(
                block_id="B1", text="See Figs.1 & 2.", block_type=BlockType.PARAGRAPH
            ),
            TextBlock(
                block_id="B2", text="Fig.1:First", block_type=BlockType.FIGURE_CAPTION
            ),
            TextBlock(
                block_id="B3", text="Fig.2:Second", block_type=BlockType.FIGURE_CAPTION
            ),
        ],
    )
    assert not check_consistency(manuscript, config).findings


def test_consistency_evidence_starts_unverified():
    manuscript = ManuscriptData(
        manuscript_id="MS",
        text_blocks=[
            TextBlock(
                block_id="B1", text="See Table 1.", block_type=BlockType.PARAGRAPH
            ),
        ],
    )
    findings = check_consistency(
        manuscript, JournalConfig(journal_name="Synthetic")
    ).findings
    assert findings
    assert findings[0].evidence[0].status == EvidenceStatus.NOT_VERIFIED


def test_metadata_evidence_is_bounded_and_unverified():
    block = TextBlock(block_id="B1", section="abstract", text="word " * 100)
    manuscript = ManuscriptData(manuscript_id="MS", text_blocks=[block])
    evidence = collect_section_evidence(manuscript, "abstract")[0]
    assert len(evidence.quote) == 240
    assert evidence.quote in block.text
    assert evidence.status == EvidenceStatus.NOT_VERIFIED


def test_formal_evidence_starts_unverified():
    title = "A long synthetic title"
    manuscript = ManuscriptData(
        manuscript_id="MS",
        title=title,
        text_blocks=[
            TextBlock(block_id="B1", text=title, block_type=BlockType.TITLE),
        ],
    )
    config = JournalConfig(journal_name="Synthetic", max_title_words=1)
    findings = check_formal_requirements(manuscript, config).findings
    assert findings
    assert findings[0].evidence[0].status == EvidenceStatus.NOT_VERIFIED


def test_report_provenance_matches_profile():
    config = JournalConfig(journal_name="Synthetic")
    equivalent = JournalConfig.model_validate_json(config.model_dump_json())
    changed = JournalConfig(journal_name="Synthetic", max_title_words=12)
    report = DeterministicScreeningEngine().run(
        ManuscriptData(manuscript_id="MS"), config
    )
    assert report.provenance.engine_version == DETERMINISTIC_ENGINE_VERSION
    assert report.provenance.journal_config_sha256 == journal_config_digest(config)
    assert journal_config_digest(config) == journal_config_digest(equivalent)
    assert journal_config_digest(config) != journal_config_digest(changed)


def test_summary_does_not_expose_source_text(tmp_path):
    path = tmp_path / "synthetic.docx"
    marker = "SYNTHETIC_PRIVATE_MARKER"
    doc = Document()
    doc.add_heading(marker, level=0)
    doc.add_heading("Abstract", level=1)
    doc.add_paragraph(marker)
    doc.save(path)
    result = ScreeningPipeline().run(
        path,
        ProcessingRequest(classification="synthetic"),
        JournalConfig(journal_name=marker, max_abstract_words=1),
    )
    assert result.status == PipelineStatus.COMPLETED
    assert result.ingestion.manuscript is not None
    assert "manuscript" not in result.ingestion.model_dump()
    summary = result.to_summary()
    assert marker not in summary.model_dump_json()
    assert set(summary.model_dump()) == {
        "status",
        "total_findings",
        "human_verification_required",
        "assessment_statuses",
    }
    assert summary.total_findings == result.report.total_findings
    assert summary.human_verification_required is True


def test_denied_summary_has_no_assessments():
    result = ScreeningPipeline().run(
        "unused.docx",
        ProcessingRequest(),
        JournalConfig(journal_name="Synthetic"),
    )
    summary = result.to_summary()
    assert summary.status == PipelineStatus.DENIED
    assert summary.total_findings == 0
    assert summary.assessment_statuses == {}
