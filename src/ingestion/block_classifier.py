import re

from src.editorial_pipeline.screening_models import BlockType

# Match whole labels or fully letter-spaced labels without changing evidence.
_TABLE = r"(?:Table|T[^\S\r\n]+a[^\S\r\n]+b[^\S\r\n]+l[^\S\r\n]+e)\s+"
_FIGURE = (
    r"(?:Figure\.?\s+|F[^\S\r\n]+i[^\S\r\n]+g[^\S\r\n]+u[^\S\r\n]+r[^\S\r\n]+e\s+"
    r"|Fig(?:\.\s*|\s+))"
)
_NUMBER = r"(?P<number>[1-9]\d*)"
_SEPARATOR = r"(?:\s*\.\s+|\s*[:\-–—]\s*)\S"

TABLE_CAPTION_PATTERN = re.compile(rf"^\s*{_TABLE}{_NUMBER}{_SEPARATOR}", re.I)
FIGURE_CAPTION_PATTERN = re.compile(rf"^\s*{_FIGURE}{_NUMBER}{_SEPARATOR}", re.I)
TABLE_LABEL_PATTERN = re.compile(rf"^\s*{_TABLE}{_NUMBER}\b", re.I)
FIGURE_LABEL_PATTERN = re.compile(rf"^\s*{_FIGURE}{_NUMBER}\b", re.I)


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
