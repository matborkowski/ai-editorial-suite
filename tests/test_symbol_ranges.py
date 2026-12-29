"""Synthetic Word Symbol separators in cross-references."""

import pytest
from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn

from src.editorial_pipeline.journal_config import load_journal_config
from src.editorial_pipeline.screening.consistency import check_consistency
from src.ingestion.docx_parser_v2 import extract_manuscript


def symbol(run, font="Symbol", code="F02D"):
    node = OxmlElement("w:sym")
    node.set(qn("w:font"), font)
    node.set(qn("w:char"), code)
    run._r.append(node)


def parse(doc, tmp_path):
    path = tmp_path / "synthetic.docx"
    doc.save(path)
    return extract_manuscript(path)


@pytest.mark.parametrize("kind", ["Table", "Figure"])
def test_range_matching(tmp_path, kind):
    doc = Document()
    doc.add_heading("Synthetic article", level=0)
    doc.add_heading("Results", level=1)
    doc.add_paragraph(f"See {kind}s 1-6.")
    p = doc.add_paragraph(f"See {kind}s ")
    p.add_run("7")
    symbol(p.add_run())
    p.add_run("12.")
    for number in range(1, 13):
        doc.add_paragraph(f"{kind} {number}. Example data")
    m = parse(doc, tmp_path)
    assert not check_consistency(m, load_journal_config()).findings
    expected = f"See {kind}s 7-12."
    assert expected in m.sections["results"]
    assert expected in m.full_text
    assert m.text_blocks[3].text == expected


def test_same_run_and_multiple_symbols(tmp_path):
    doc = Document()
    doc.add_heading("Results", level=1)
    run = doc.add_paragraph().add_run("Figs. 1")
    symbol(run, "symbol", "f02d")
    run.add_text("3 and Tables 4")
    symbol(run)
    run.add_text("6.")
    assert parse(doc, tmp_path).sections["results"] == "Figs. 1-3 and Tables 4-6."


@pytest.mark.parametrize("font,code", [("Wingdings", "F02D"), ("Symbol", "F0B1")])
def test_unrelated_glyph_not_reinterpreted(tmp_path, font, code):
    doc = Document()
    doc.add_heading("Results", level=1)
    p = doc.add_paragraph("Tables 7")
    symbol(p.add_run(), font, code)
    p.add_run("12.")
    assert parse(doc, tmp_path).sections["results"] == p.text


def test_only_reference_separator_changes(tmp_path):
    doc = Document()
    doc.add_heading("Results", level=1)
    p = doc.add_paragraph("Table 712 and 7")
    symbol(p.add_run())
    p.add_run("12 mg. See Tables 7")
    symbol(p.add_run())
    p.add_run("12.")
    assert parse(doc, tmp_path).sections["results"] == p.text.replace(
        "Tables 712", "Tables 7-12"
    )


def test_genuine_table_number_survives(tmp_path):
    doc = Document()
    doc.add_heading("Results", level=1)
    p = doc.add_paragraph("See Table 7")
    p.add_run("12.")
    m = parse(doc, tmp_path)
    findings = check_consistency(m, load_journal_config()).findings
    assert [f.finding_id for f in findings] == ["CONS-005-712"]
    assert findings[0].evidence[0].quote == "See Table 712."
