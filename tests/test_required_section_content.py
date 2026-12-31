"""M27-06: the same six structural controls for all 11 profile/section pairs."""

import pytest
from docx import Document

from src.editorial_pipeline.journal_config import PROFILE_PATHS, load_journal_config
from src.editorial_pipeline.screening.deterministic_engine import (
    DeterministicScreeningEngine,
    journal_config_digest,
)
from src.editorial_pipeline.screening.evidence_verifier import EvidenceVerifier
from src.editorial_pipeline.screening_models import (
    AssessmentCategory,
    AssessmentStatus,
    EvidenceStatus,
    Severity,
)
from src.ingestion.docx_parser_v2 import extract_manuscript

_COMMON = ("introduction", "conclusion", "funding", "conflicts_of_interest")
_REQUIRED = {
    "research_article": (*_COMMON, "methods", "results", "discussion"),
    "narrative_review": _COMMON,
}


def _document():
    doc = Document()
    doc.add_heading("Synthetic study", level=0)
    doc.add_paragraph("Abstract: " + "Synthetic study with analytical data. " * 22)
    doc.add_paragraph("Keywords: chromatography; validation; precision")
    return doc


def _add_body(doc, variant):
    if variant in ("subheading", "subheading_with_text"):
        doc.add_heading("Additional details", level=2)
    if variant in ("text", "subheading_with_text"):
        doc.add_paragraph("Synthetic section content.")
    if variant in ("empty_table", "filled_table"):
        table = doc.add_table(rows=2, cols=2)
        if variant == "filled_table":
            table.cell(1, 1).text = "0"


def _completeness(report):
    return next(
        a for a in report.assessments if a.category == AssessmentCategory.COMPLETENESS
    )


@pytest.mark.parametrize(
    "profile, section",
    [(name, key) for name, sections in _REQUIRED.items() for key in sections],
)
@pytest.mark.parametrize(
    "variant, empty",
    [
        ("heading_only", True),
        ("empty_table", True),
        ("subheading", True),
        ("text", False),
        ("filled_table", False),
        ("subheading_with_text", False),
    ],
)
def test_required_section_content(tmp_path, profile, section, variant, empty):
    config = load_journal_config(PROFILE_PATHS[profile])
    doc = _document()
    for key in config.required_sections:
        doc.add_heading(key.replace("_", " ").title(), level=1)
        _add_body(doc, variant if key == section else "text")
    path = tmp_path / "synthetic.docx"
    doc.save(path)

    manuscript = extract_manuscript(path)
    report = DeterministicScreeningEngine().run(manuscript, config)
    assert report.provenance.journal_config_sha256 == journal_config_digest(config)
    result = _completeness(report)
    if not empty:
        assert result.status == AssessmentStatus.NO_ISSUES_DETECTED
        assert not result.findings
        return

    assert result.status == AssessmentStatus.ISSUES_DETECTED
    (finding,) = result.findings
    assert finding.finding_id == f"COMP-007-{section.upper()}"
    assert finding.severity == Severity.MAJOR
    blocks = [b for b in manuscript.text_blocks if b.section == section]
    assert len(blocks) == (1 if variant == "heading_only" else 2)
    assert [(e.block_id, e.quote) for e in finding.evidence] == [
        (b.block_id, b.text) for b in blocks
    ]
    assert all(e.status == EvidenceStatus.NOT_VERIFIED for e in finding.evidence)
    verified = EvidenceVerifier(manuscript).verify_report(report)
    (confirmed,) = _completeness(verified).findings
    assert confirmed.evidence
    assert all(e.status == EvidenceStatus.VERIFIED for e in confirmed.evidence)


@pytest.mark.parametrize(
    "rows, cols, value, empty",
    [(1, 1, "", True), (2, 3, " \t\n ", True), (1, 1, "|", False), (2, 3, "|", False)],
)
def test_table_separators_are_distinct_from_cell_text(
    tmp_path, rows, cols, value, empty
):
    doc = _document()
    doc.add_heading("Methods", level=1)
    doc.add_heading("Instrument setup", level=2)
    table = doc.add_table(rows=rows, cols=cols)
    table.cell(0, 0).text = value
    path = tmp_path / "table.docx"
    doc.save(path)
    manuscript = extract_manuscript(path)
    result = DeterministicScreeningEngine().run(manuscript, load_journal_config())
    ids = {f.finding_id for f in _completeness(result).findings}
    assert ("COMP-007-METHODS" in ids) == empty


@pytest.mark.parametrize("with_text", [False, True])
def test_combined_section_preserves_extraction_warning(tmp_path, with_text):
    doc = _document()
    doc.add_heading("Results and Discussion", level=1)
    doc.add_heading("Additional details", level=2)
    table = doc.add_table(rows=2, cols=2)
    table.cell(0, 0).merge(table.cell(0, 1))
    if with_text:
        doc.add_paragraph("Synthetic section content.")
    path = tmp_path / "combined.docx"
    doc.save(path)
    manuscript = extract_manuscript(path)
    result = DeterministicScreeningEngine().run(manuscript, load_journal_config())
    ids = {f.finding_id for f in _completeness(result).findings}
    assert "COMP-008-001" in ids
    assert "COMP-006-RESULTS" not in ids
    assert "COMP-006-DISCUSSION" not in ids
    assert {key for key in ids if key.startswith("COMP-007-")} == (
        set() if with_text else {"COMP-007-RESULTS", "COMP-007-DISCUSSION"}
    )
