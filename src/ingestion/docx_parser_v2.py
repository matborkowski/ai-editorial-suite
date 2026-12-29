import re
from io import BytesIO
from os import fstat
from pathlib import Path
from stat import S_ISREG
from uuid import uuid4
from zipfile import ZIP_DEFLATED, ZIP_STORED, BadZipFile, ZipFile

from docx import Document
from docx.opc.exceptions import PackageNotFoundError
from docx.table import Table
from docx.text.paragraph import Paragraph

from src.editorial_pipeline.screening_models import (
    BlockType,
    ManuscriptData,
    TextBlock,
)
from src.ingestion.block_classifier import (
    classify_paragraph,
)


class DocumentParsingError(Exception):
    """Raised when a DOCX document cannot be parsed."""


# Conservative demo limits, independent of caller-supplied journal settings.
MAX_DOCX_FILE_BYTES = 25 * 1024 * 1024
MAX_DOCX_TOTAL_UNCOMPRESSED_BYTES = 100 * 1024 * 1024
MAX_DOCX_MEMBER_BYTES = 32 * 1024 * 1024
MAX_DOCX_MEMBERS = 2048


def _validated_docx_stream(path: Path) -> BytesIO:
    """Check ZIP metadata before parsing, using one bounded file snapshot.

    These limits constrain archive size, not the parser's total memory or CPU.
    """
    with path.open("rb") as source:
        if not S_ISREG(fstat(source.fileno()).st_mode):
            raise DocumentParsingError("DOCX input must be a regular file")
        if fstat(source.fileno()).st_size > MAX_DOCX_FILE_BYTES:
            raise DocumentParsingError("DOCX file size limit exceeded")
        payload = source.read(MAX_DOCX_FILE_BYTES + 1)

    if len(payload) > MAX_DOCX_FILE_BYTES:
        raise DocumentParsingError("DOCX file size limit exceeded")

    stream = BytesIO(payload)
    with ZipFile(stream) as archive:
        members = archive.infolist()
        if len(members) > MAX_DOCX_MEMBERS:
            raise DocumentParsingError("DOCX archive member count limit exceeded")

        seen = set()
        total_size = 0
        for member in members:
            if member.filename in seen:
                raise DocumentParsingError("DOCX archive contains duplicate members")
            seen.add(member.filename)

            if member.flag_bits & 1:
                raise DocumentParsingError(
                    "Encrypted DOCX archive members are unsupported"
                )
            if member.compress_type not in (ZIP_STORED, ZIP_DEFLATED):
                raise DocumentParsingError("Unsupported DOCX archive compression")

            if member.file_size > MAX_DOCX_MEMBER_BYTES:
                raise DocumentParsingError("DOCX archive member size limit exceeded")

            total_size += member.file_size
            if total_size > MAX_DOCX_TOTAL_UNCOMPRESSED_BYTES:
                raise DocumentParsingError(
                    "DOCX archive total uncompressed size limit exceeded"
                )

    stream.seek(0)
    return stream


SECTION_ALIASES = {
    "abstract": "abstract",
    "keywords": "keywords",
    "key words": "keywords",
    "introduction": "introduction",
    "background": "background",
    "materials": "materials",
    "methods": "methods",
    "materials and methods": "methods",
    "materials & methods": "methods",
    "methodology": "methods",
    "experimental": "methods",
    "experimental section": "methods",
    "results": "results",
    "discussion": "discussion",
    "results and discussion": "results_and_discussion",
    "results & discussion": "results_and_discussion",
    "conclusion": "conclusion",
    "conclusions": "conclusion",
    "references": "references",
    "funding": "funding",
    "acknowledgments": "acknowledgments",
    "acknowledgements": "acknowledgments",
    "conflict of interest": "conflicts_of_interest",
    "conflicts of interest": "conflicts_of_interest",
    "data availability": "data_availability",
    "supplementary materials": "supplementary_materials",
    "author contributions": "author_contributions",
    "author contribution": "author_contributions",
    "competing interests": "conflicts_of_interest",
    "declaration of competing interest": "conflicts_of_interest",
    "data availability statement": "data_availability",
    "institutional review board statement": "ethics",
    "informed consent statement": "ethics",
    "ethics statement": "ethics",
    "ethical approval": "ethics",
}


def normalize_heading(text: str) -> str:

    text = text.strip().lower()
    # Ignore the editorial prefix only for matching. Preserve the source block.
    text = re.sub(r"^\{p1\}\s+", "", text)

    text = re.sub(
        r"^\d+(?:\.\d+)*[.)]?\s+",
        "",
        text,
    )

    return text.rstrip(".:").strip()


def recognize_section(text: str) -> str | None:

    return SECTION_ALIASES.get(normalize_heading(text))


ADMINISTRATIVE_SECTIONS = frozenset(
    {
        "references",
        "funding",
        "acknowledgments",
        "conflicts_of_interest",
        "data_availability",
        "supplementary_materials",
        "author_contributions",
        "ethics",
    }
)


def heading_level(paragraph: Paragraph) -> int | None:
    """Return Word's outline level (1–9), including inherited styles.

    An explicit body-text outline level (9 in OOXML) is not a heading.
    """

    def read_level(element):
        values = element.xpath("./w:pPr/w:outlineLvl/@w:val")
        if not values:
            return False, None
        value = values[0]
        if value in tuple(str(i) for i in range(9)):
            return True, int(value) + 1
        return True, None

    found, level = read_level(paragraph._p)
    if found:
        return level

    style = paragraph.style
    seen = set()
    while style is not None and style.style_id not in seen:
        seen.add(style.style_id)
        found, level = read_level(style.element)
        if found:
            return level
        match = re.fullmatch(r"heading\s+([1-9])", style.name.lower())
        if match:
            return int(match.group(1))
        style = style.base_style
    return None


def extract_table_text(table: Table) -> str:

    rows = []

    for row in table.rows:
        cells = [cell.text.strip().replace("\n", " ") for cell in row.cells]

        rows.append(" | ".join(cells))

    return "\n".join(rows)


def extract_keywords(text: str) -> list[str]:

    # Normalize only the parsed list. Keep the original text for evidence.
    text = text.rstrip().removesuffix(".")
    return [keyword.strip() for keyword in re.split(r"[;,]", text) if keyword.strip()]


def extract_manuscript(
    path: str | Path,
) -> ManuscriptData:

    path = Path(path)

    if not path.exists():
        raise FileNotFoundError(path)

    if path.suffix.lower() != ".docx":
        raise ValueError("Unsupported document format")

    try:
        with _validated_docx_stream(path) as stream:
            doc = Document(stream)

    except (BadZipFile, PackageNotFoundError) as exc:
        raise DocumentParsingError("Invalid or corrupted DOCX document") from exc

    title = ""
    current_section = None
    section_stack: list[tuple[int, str | None]] = []
    front_matter = True
    paragraph_number = 0

    keywords = []
    sections = {}
    text_blocks = []
    warnings = []

    def add_block(
        text: str,
        section: str | None,
        paragraph: int | None = None,
        block_type: BlockType = BlockType.UNKNOWN,
    ) -> None:

        text_blocks.append(
            TextBlock(
                block_id=f"BLOCK-{len(text_blocks) + 1:04d}",
                text=text,
                section=section,
                paragraph=paragraph,
                block_type=block_type,
            )
        )

    def append_section(
        section: str,
        text: str,
    ) -> None:

        sections.setdefault(section, []).append(text)

    def finish_keywords() -> None:
        # A plain paragraph after the list may start another language or the body.
        nonlocal current_section, front_matter
        current_section = None
        section_stack.clear()
        front_matter = False

    def start_heading(level: int, recognized: str | None) -> str | None:
        """Resolve a heading without promoting unknown branches into LLM context."""
        while section_stack and section_stack[-1][0] >= level:
            section_stack.pop()

        if not section_stack:
            section = recognized
        else:
            parent = section_stack[-1][1]
            if parent is None or parent == "keywords":
                section = None
            elif parent in ADMINISTRATIVE_SECTIONS:
                section = parent
            elif recognized in ADMINISTRATIVE_SECTIONS:
                section = recognized
            else:
                # Structured abstracts and scientific subsections stay in their
                # recognized parent, even if a subsection name matches an alias.
                section = parent

        section_stack.append((level, section))
        return section

    for item in doc.iter_inner_content():
        # --- TABLES ---

        if isinstance(item, Table):
            has_merged_cells = bool(item._tbl.xpath(".//w:gridSpan | .//w:vMerge"))

            if has_merged_cells:
                warnings.append(
                    "Merged table cells detected; table structure may be ambiguous"
                )

            table_text = extract_table_text(item)

            if table_text.strip():
                add_block(
                    table_text,
                    current_section,
                    block_type=BlockType.TABLE,
                )

                if current_section:
                    append_section(
                        current_section,
                        table_text,
                    )

            if any(cell.tables for row in item.rows for cell in row.cells):
                warnings.append("Nested table content may be incomplete")

            continue

        # --- PARAGRAPHS ---

        if not isinstance(item, Paragraph):
            continue

        paragraph_number += 1

        text = item.text.strip()

        style = item.style.name.lower() if item.style else ""

        if bool(item._p.xpath(".//w:drawing | .//w:pict")):
            warnings.append(
                f"Image detected in paragraph "
                f"{paragraph_number}; "
                "image content not assessed"
            )

        if not text:
            continue

        # --- SECTION HEADINGS ---

        section = recognize_section(text)
        level = heading_level(item)

        if section is not None or level is not None:
            # Once the body starts, a later metadata heading must not reopen it.
            if not front_matter and section in {"abstract", "keywords"}:
                section = None

            current_section = start_heading(level or 1, section)
            if current_section not in {"abstract", "keywords"}:
                front_matter = False

            if current_section is None:
                warnings.append(
                    f"Unrecognized or ambiguous section at paragraph "
                    f"{paragraph_number}; content retained without section assignment"
                )
            elif section == current_section:
                sections.setdefault(current_section, [])
            else:
                # Preserve subsection headings in the extracted parent content.
                append_section(current_section, text)

            add_block(
                text,
                current_section,
                paragraph_number,
                BlockType.HEADING,
            )
            continue

        # --- INLINE ABSTRACT ---

        inline_abstract = re.match(
            r"^abstract\s*:\s*(.+)$",
            text,
            flags=re.IGNORECASE | re.DOTALL,
        )

        if inline_abstract and front_matter and current_section != "keywords":
            current_section = "abstract"
            section_stack[:] = [(1, current_section)]

            abstract_text = inline_abstract.group(1).strip()

            append_section(
                "abstract",
                abstract_text,
            )

            add_block(
                text,
                current_section,
                paragraph_number,
                BlockType.PARAGRAPH,
            )

            continue

        # --- INLINE KEYWORDS ---

        inline_keywords = re.match(
            r"^(?:keywords|key words)\s*:\s*(.+)$",
            text,
            flags=re.IGNORECASE | re.DOTALL,
        )

        if inline_keywords and front_matter:
            keyword_text = inline_keywords.group(1)
            keywords.extend(extract_keywords(keyword_text))
            append_section("keywords", keyword_text)
            add_block(text, "keywords", paragraph_number, BlockType.PARAGRAPH)
            finish_keywords()
            continue

        # --- PARAGRAPH CLASSIFICATION ---

        block_type = classify_paragraph(
            text,
            style,
        )

        # --- TITLE IDENTIFICATION ---

        if (
            front_matter
            and not title
            and not section_stack
            and current_section is None
            and block_type
            not in (
                BlockType.TABLE_CAPTION,
                BlockType.FIGURE_CAPTION,
            )
            and (style == "title" or style == "normal")
        ):
            title = text

            if style != "title":
                warnings.append("Title inferred from the first eligible paragraph")

            add_block(
                text,
                None,
                paragraph_number,
                BlockType.TITLE,
            )

            continue

        # --- KEYWORDS AND SECTION CONTENT ---

        if current_section == "keywords":
            keywords.extend(extract_keywords(text))

        if current_section:
            append_section(
                current_section,
                text,
            )

        add_block(
            text,
            current_section,
            paragraph_number,
            block_type,
        )

        # Under a standalone heading the list may span paragraphs.
        # An explicit final period ends it before unstyled text can leak in.
        if current_section == "keywords" and text.endswith("."):
            finish_keywords()

    # --- FINAL MANUSCRIPT DATA ---

    normalized_sections = {
        name: "\n".join(content) for name, content in sections.items()
    }

    if not title:
        warnings.append("Manuscript title not identified")

    if not normalized_sections.get("abstract"):
        warnings.append("Abstract not identified")

    if not text_blocks:
        warnings.append("No extractable text identified")

    return ManuscriptData(
        manuscript_id=str(uuid4()),
        title=title,
        abstract=normalized_sections.get(
            "abstract",
            "",
        ),
        keywords=keywords,
        sections=normalized_sections,
        text_blocks=text_blocks,
        full_text="\n".join(block.text for block in text_blocks),
        source_format="docx",
        extraction_warnings=list(dict.fromkeys(warnings)),
    )
