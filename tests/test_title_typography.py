"""Synthetic title and author lines sharing a paragraph style."""

import pytest
from docx import Document
from docx.enum.style import WD_STYLE_TYPE
from docx.shared import Pt

from src.editorial_pipeline.screening_models import BlockType
from src.ingestion.docx_parser_v2 import extract_manuscript

TITLE = "A comparative analysis of synthetic samples"
WARNING = "Title inferred from front matter and font size"


def parse(
    tmp_path,
    *,
    text=TITLE,
    size=18,
    authors="Ada Example, Bob Sample",
    kind="Article",
    base=10,
    explicit=False,
    character=False,
):
    doc = Document()
    for name in ("Press_1.1_article_type", "Press_1.3_authornames"):
        style = doc.styles.add_style(name, WD_STYLE_TYPE.PARAGRAPH)
    if base:
        style.font.size = Pt(base)
    doc.add_paragraph(kind, style="Press_1.1_article_type")
    line = doc.add_paragraph(style=style)
    run = line.add_run(text)
    run.bold = True
    if character:
        cs = doc.styles.add_style("Large text", WD_STYLE_TYPE.CHARACTER)
        cs.font.size = Pt(size)
        run.style = cs
    else:
        run.font.size = Pt(size)
    names = doc.add_paragraph(authors, style=style)
    names.add_run("1").font.size = Pt(7)
    if explicit:
        doc.add_paragraph("Actual title", style="Title")
    doc.add_paragraph("Abstract: Example.")
    path = tmp_path / "synthetic.docx"
    doc.save(path)
    return extract_manuscript(path)


@pytest.mark.parametrize("character", [True, False])
def test_shared_style_title(tmp_path, character):
    m = parse(tmp_path, character=character)
    assert m.title == TITLE
    assert m.text_blocks[1].block_type == BlockType.TITLE
    assert m.text_blocks[1].text == TITLE
    assert m.text_blocks[1].paragraph == 2
    assert m.text_blocks[2].block_type == BlockType.PARAGRAPH
    assert m.abstract == "Example."
    assert m.extraction_warnings == [WARNING]


@pytest.mark.parametrize(
    "options",
    [
        {"size": 10},
        {"size": 11},
        {"size": 8},
        {"base": None},
        {"authors": "Another line of prose"},
        {"kind": "Methods"},
        {"text": "Ada Example, Bob Sample, Chris Test"},
        {"text": "Correspondence for this study at author@example.org"},
        {"text": "Author ORCID for the corresponding researcher"},
        {"text": "Figure 1. Synthetic test data"},
        {"text": "A B C D E F"},
    ],
)
def test_ambiguous_layout(tmp_path, options):
    m = parse(tmp_path, **options)
    assert not m.title
    assert WARNING not in m.extraction_warnings


def test_explicit_title_wins(tmp_path):
    m = parse(tmp_path, explicit=True)
    assert m.title == "Actual title"
    assert WARNING not in m.extraction_warnings


@pytest.mark.parametrize(
    "default, markers, title_size, author_size, expected",
    [
        ("20", 3, 18, None, True),
        ("30", 2, 18, None, True),
        ("32", 3, 18, None, False),
        ("20", 1, 18, None, False),
        ("20", 3, 18, 17, False),
        ("40", 3, 18, 10, True),
        (None, 3, 18, None, True),
        (None, 3, 12, None, False),
        (None, 0, 18, None, False),
        ("invalid", 3, 18, None, False),
    ],
)
def test_author_size_inheritance(
    tmp_path, default, markers, title_size, author_size, expected
):
    from docx.oxml.ns import qn

    doc = Document()
    node = doc.styles.element.xpath("./w:docDefaults/w:rPrDefault/w:rPr/w:sz")[0]
    if default is None:
        node.getparent().remove(node)
    else:
        node.set(qn("w:val"), default)
    doc.styles.add_style("Press_1.1_article_type", WD_STYLE_TYPE.PARAGRAPH)
    style = doc.styles.add_style("Press_1.3_authornames", WD_STYLE_TYPE.PARAGRAPH)
    doc.add_paragraph("Article", style="Press_1.1_article_type")
    line = doc.add_paragraph(style=style)
    for part in ("A comparative ", "analysis of ", "synthetic samples"):
        line.add_run(part).font.size = Pt(title_size)
    names = doc.add_paragraph(style=style)
    for i, name in enumerate(("Ada Example", ", Bob Sample", ", Chris Test")):
        run = names.add_run(name)
        if author_size:
            run.font.size = Pt(author_size)
        if i < markers:
            names.add_run(str(i + 1)).font.superscript = True
    doc.add_paragraph("Abstract: Example.")
    path = tmp_path / "inherited.docx"
    doc.save(path)
    m = extract_manuscript(path)
    assert m.title == (TITLE if expected else "")
    assert (WARNING in m.extraction_warnings) == expected
    assert m.text_blocks[2].block_type == BlockType.PARAGRAPH
    assert m.abstract == "Example."
