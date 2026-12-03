
import re

from src.editorial_pipeline.screening_models import BlockType


TABLE_CAPTION_PATTERN = re.compile(
    r"^\s*Table\s+(?P<number>[1-9]\d*)"
    r"(?:\s*\.\s+|\s*[:\-–—]\s*)\S",
    flags=re.IGNORECASE,
)

FIGURE_CAPTION_PATTERN = re.compile(
    r"^\s*(?:Figure\s+|Fig(?:\.\s*|\s+))(?P<number>[1-9]\d*)"
    r"(?:\s*\.\s+|\s*[:\-–—]\s*)\S",
    flags=re.IGNORECASE,
)

TABLE_LABEL_PATTERN = re.compile(
    r"^\s*Table\s+[1-9]\d*\b",
    flags=re.IGNORECASE,
)

FIGURE_LABEL_PATTERN = re.compile(
    r"^\s*(?:Figure\s+|Fig(?:\.\s*|\s+))[1-9]\d*\b",
    flags=re.IGNORECASE,
)


def classify_paragraph(
    text: str,
    style: str = "",
    *,
    is_title: bool = False,
    is_section_heading: bool = False,
) -> BlockType:

    text = text.strip()
    style = style.strip().lower()

    if not text:
        return BlockType.UNKNOWN

    if is_title:
        return BlockType.TITLE

    if is_section_heading:
        return BlockType.HEADING

    # Explicit caption styles provide additional evidence.

    if "caption" in style:

        if TABLE_LABEL_PATTERN.match(text):
            return BlockType.TABLE_CAPTION

        if FIGURE_LABEL_PATTERN.match(text):
            return BlockType.FIGURE_CAPTION

        return BlockType.UNKNOWN

    # Conservative text-based caption recognition.

    if TABLE_CAPTION_PATTERN.match(text):
        return BlockType.TABLE_CAPTION

    if FIGURE_CAPTION_PATTERN.match(text):
        return BlockType.FIGURE_CAPTION

    # Structural paragraph styles.

    if style == "title":
        return BlockType.TITLE

    if style.startswith("heading"):
        return BlockType.HEADING

    return BlockType.PARAGRAPH
