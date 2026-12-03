import pytest

from src.editorial_pipeline.screening.context_builder import (
    build_methodology_context,
)
from src.editorial_pipeline.screening_models import (
    BlockType,
    ManuscriptData,
    TextBlock,
)


@pytest.fixture
def manuscript():
    return ManuscriptData(
        manuscript_id="MS-SYNTHETIC",
        title="Synthetic analytical method",
        full_text="DO NOT INCLUDE THIS FULL TEXT FIELD",
        text_blocks=[
            TextBlock(
                block_id="B1",
                section="abstract",
                block_type=BlockType.PARAGRAPH,
                text="Abstract text.",
            ),
            TextBlock(
                block_id="B2",
                section="introduction",
                block_type=BlockType.PARAGRAPH,
                text="Research objective.",
            ),
            TextBlock(
                block_id="B3",
                section="methods",
                block_type=BlockType.HEADING,
                text="Materials and Methods",
            ),
            TextBlock(
                block_id="B4",
                section="methods",
                block_type=BlockType.TABLE,
                text="Instrument | Setting",
            ),
            TextBlock(
                block_id="B5",
                section="results",
                block_type=BlockType.FIGURE_CAPTION,
                text="Figure 1. Results",
            ),
            TextBlock(
                block_id="B6",
                section="discussion",
                block_type=BlockType.PARAGRAPH,
                text="Interpretation.",
            ),
            TextBlock(
                block_id="B7",
                section="conclusion",
                block_type=BlockType.PARAGRAPH,
                text="Conclusion.",
            ),
            TextBlock(
                block_id="B8",
                section="references",
                block_type=BlockType.PARAGRAPH,
                text="Excluded reference.",
            ),
            TextBlock(
                block_id="B9",
                section="funding",
                block_type=BlockType.PARAGRAPH,
                text="Excluded funding.",
            ),
            TextBlock(
                block_id="B10",
                section="methods",
                block_type=BlockType.UNKNOWN,
                text="Unclassified block.",
            ),
            TextBlock(
                block_id="B11",
                section=None,
                block_type=BlockType.TITLE,
                text="Title block outside section.",
            ),
        ],
        extraction_warnings=["Image content not assessed."],
    )


def test_methodology_context_selects_only_allowed_sections(manuscript):
    context = build_methodology_context(manuscript)

    assert context.block_ids == (
        "B1",
        "B2",
        "B3",
        "B4",
        "B5",
        "B6",
        "B7",
    )
    assert "B8" not in context.block_ids
    assert "B9" not in context.block_ids
    assert "B10" not in context.block_ids
    assert "B11" not in context.block_ids


def test_context_does_not_use_full_text_field(manuscript):
    context = build_methodology_context(manuscript)

    assert all(
        "DO NOT INCLUDE THIS FULL TEXT FIELD" not in block.text
        for block in context.blocks
    )
    assert all("Excluded reference." not in block.text for block in context.blocks)


def test_context_preserves_source_metadata_and_order(manuscript):
    context = build_methodology_context(manuscript)

    assert context.assessment == "methodology"
    assert context.manuscript_id == manuscript.manuscript_id
    assert context.blocks[3].block_type == BlockType.TABLE
    assert context.blocks[3].section == "methods"
    assert context.extraction_warnings == ("Image content not assessed.",)


def test_context_is_independent_copy_of_source_blocks(manuscript):
    context = build_methodology_context(manuscript)

    context.blocks[0].text = "Changed in context"

    assert manuscript.text_blocks[0].text == "Abstract text."


def test_empty_methodology_context_is_explicit():
    manuscript = ManuscriptData(
        manuscript_id="MS-EMPTY",
        full_text="Some text with no classified blocks.",
        text_blocks=[
            TextBlock(
                block_id="B1",
                section="references",
                block_type=BlockType.PARAGRAPH,
                text="Reference only.",
            )
        ],
    )

    context = build_methodology_context(manuscript)

    assert context.blocks == ()
    assert context.block_ids == ()
    assert context.character_count == 0


def test_duplicate_block_ids_are_rejected():
    with pytest.raises(ValueError, match="Duplicate"):
        ManuscriptData(
            manuscript_id="MS-DUPLICATE",
            text_blocks=[
                TextBlock(
                    block_id="B1",
                    section="methods",
                    block_type=BlockType.PARAGRAPH,
                    text="First.",
                ),
                TextBlock(
                    block_id="B1",
                    section="results",
                    block_type=BlockType.PARAGRAPH,
                    text="Second.",
                ),
            ],
        )
