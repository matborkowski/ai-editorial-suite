"""RMP-05: diagnostics must remain an allowlisted aggregate."""

import json

import pytest
from docx import Document

import main_editorial
from src.editorial_pipeline.screening_models import (
    AssessmentCategory,
    AssessmentStatus,
    CategoryAssessment,
    Finding,
    ScreeningReport,
    Severity,
)

_MARKER = "PRIVATE-MARKER-DO-NOT-OUTPUT"


@pytest.mark.parametrize(
    "args",
    [
        ["--classification", "public", "--a"],
        ["--classification", "public", "--author"],
        ["--classification", "public", "--authorize", "--diagnostics"],
        ["--classification", "synthetic", "--authorized", "--diag"],
        ["--classification", "public", "--authorized", _MARKER],
        ["--classification", _MARKER],
        ["--profile", _MARKER],
        [f"--authorized={_MARKER}"],
    ],
)
def test_invalid_cli_arguments_are_private_and_stop_before_loading(
    args, monkeypatch, capsys
):
    def forbidden(*args, **kwargs):
        pytest.fail("Invalid arguments must stop before configuration or screening")

    monkeypatch.setattr(main_editorial, "load_journal_config", forbidden)
    monkeypatch.setattr(main_editorial, "ScreeningPipeline", forbidden)
    with pytest.raises(SystemExit) as exc:
        main_editorial.main(["--path", f"{_MARKER}.docx", *args])
    assert exc.value.code == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert _MARKER not in captured.err
    assert "--help" in captured.err


def test_rule_counts_never_include_dynamic_identifiers_or_text():
    findings = [
        Finding(
            finding_id=identifier,
            category=AssessmentCategory.COMPLETENESS,
            severity=Severity.MAJOR,
            title=_MARKER,
            description=_MARKER,
            recommended_action=_MARKER,
        )
        for identifier in (
            f"COMP-006-{_MARKER}",
            "COMP-006-ANOTHER",
            f"UNKNOWN-{_MARKER}",
        )
    ]
    report = ScreeningReport(
        report_id="report",
        manuscript_id="manuscript",
        manuscript_title=_MARKER,
        assessments=[
            CategoryAssessment(
                category=AssessmentCategory.COMPLETENESS,
                status=AssessmentStatus.ISSUES_DETECTED,
                findings=findings,
            )
        ],
    )
    rows = main_editorial._diagnostic_counts(report)
    assert rows == [
        {
            "rule_family": "COMP-006",
            "category": "completeness",
            "severity": "major",
            "label": "Required section not identified",
            "count": 2,
        },
        {
            "rule_family": "UNCLASSIFIED",
            "category": "completeness",
            "severity": "major",
            "label": "Unclassified rule family",
            "count": 1,
        },
    ]
    assert _MARKER not in json.dumps(rows)


@pytest.mark.parametrize(
    "classification, authorized",
    [
        ("unknown", True),
        ("confidential", True),
        ("public", False),
        ("synthetic", False),
    ],
)
def test_diagnostics_denial_before_pipeline(classification, authorized, monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("Pipeline must not run for denied diagnostics")

    monkeypatch.setattr(main_editorial, "ScreeningPipeline", forbidden)
    argv = [
        "--path",
        "unused.docx",
        "--classification",
        classification,
        "--diagnostics",
    ]
    if authorized:
        argv.append("--authorized")
    with pytest.raises(SystemExit) as exc:
        main_editorial.main(argv)
    assert exc.value.code == 2


@pytest.mark.parametrize("classification", ["public", "synthetic"])
def test_diagnostic_cli_preserves_summary_and_omits_text(
    classification, tmp_path, capsys
):
    path = tmp_path / "synthetic.docx"
    doc = Document()
    doc.add_heading(_MARKER, level=0)
    doc.add_paragraph("Synthetic text for testing only.")
    doc.save(path)
    argv = [
        "--path",
        str(path),
        "--classification",
        classification,
        "--authorized",
    ]
    assert main_editorial.main(argv) == 0
    ordinary = json.loads(capsys.readouterr().out)
    assert "diagnostic_counts" not in ordinary
    assert main_editorial.main([*argv, "--diagnostics"]) == 0
    output = capsys.readouterr().out
    assert _MARKER not in output
    assert str(path) not in output
    diagnostic = json.loads(output)
    counts = diagnostic.pop("diagnostic_counts")
    assert diagnostic == ordinary
    assert counts
    assert sum(row["count"] for row in counts) == ordinary["total_findings"]


def test_diagnostic_error_is_sanitized(tmp_path, capsys, monkeypatch):
    path = tmp_path / "synthetic.docx"
    doc = Document()
    doc.add_paragraph("Synthetic text for testing only.")
    doc.save(path)

    def fail(_report):
        raise ValueError(_MARKER)

    monkeypatch.setattr(main_editorial, "_diagnostic_counts", fail)
    argv = [
        "--path",
        str(path),
        "--classification",
        "synthetic",
        "--authorized",
        "--diagnostics",
    ]
    assert main_editorial.main(argv) == 1
    assert capsys.readouterr().out == "Diagnostics failed.\n"
