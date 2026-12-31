import json
from io import BytesIO

import pytest
from docx import Document

from main_editorial import main
from src.editorial_pipeline.journal_config import PROFILE_PATHS, load_journal_config
from src.editorial_pipeline.screening.deterministic_engine import journal_config_digest
from src.editorial_pipeline.ui_adapter import screen_synthetic_upload


def test_only_section_policy_and_type_change():
    research, review = [
        load_journal_config(PROFILE_PATHS[name])
        for name in ("research_article", "narrative_review")
    ]
    assert review.manuscript_type == "narrative_review"
    assert review.required_sections == (
        "introduction",
        "conclusion",
        "funding",
        "conflicts_of_interest",
    )
    assert set(research.required_sections) - set(review.required_sections) == {
        "methods",
        "results",
        "discussion",
    }
    excluded = {"manuscript_type", "required_sections"}
    assert research.model_dump(exclude=excluded) == review.model_dump(exclude=excluded)
    assert journal_config_digest(research) != journal_config_digest(review)
    with pytest.raises(SystemExit) as exc:
        main(
            ["--path", "unused", "--profile", "narrative_review", "--config", "unused"]
        )
    assert exc.value.code == 2


def test_review_diagnostics_and_upload(tmp_path, capsys):
    doc = Document()
    doc.add_heading("Synthetic narrative review", 0)
    doc.add_paragraph("Opening without an explicit heading. See Tables 1 and 2.")
    for i in range(1, 5):
        doc.add_paragraph(f"T a b l e {i}. Synthetic observations.")
        doc.add_table(rows=2, cols=2)
    for heading in ("Conclusions", "Funding", "Conflicts of Interest"):
        doc.add_heading(heading, 1)
        doc.add_paragraph("Synthetic text.")
    stream = BytesIO()
    doc.save(stream)
    path = tmp_path / "review.docx"
    path.write_bytes(stream.getvalue())

    def counts(*args):
        assert (
            main(
                [
                    "--path",
                    str(path),
                    "--classification",
                    "synthetic",
                    "--authorized",
                    "--diagnostics",
                    *args,
                ]
            )
            == 0
        )
        data = json.loads(capsys.readouterr().out)
        return {r["rule_family"]: r["count"] for r in data["diagnostic_counts"]}

    research = counts()
    assert research == counts("--profile", "research_article")
    review = counts("--profile", "narrative_review")
    assert research["COMP-006"] == 4
    assert review == {**research, "COMP-006": 1}
    assert review["CONS-007"] == 2
    assert review == counts("--config", str(PROFILE_PATHS["narrative_review"]))
    assert screen_synthetic_upload(
        stream.getvalue(), confirmed=True, profile="narrative_review"
    ).total_findings == sum(review.values())
