
import re
from collections import defaultdict

from src.editorial_pipeline.screening_models import (
    AssessmentCategory,
    AssessmentStatus,
    BlockType,
    CategoryAssessment,
    Evidence,
    EvidenceStatus,
    Finding,
    JournalConfig,
    ManuscriptData,
    Severity,
    TextBlock,
)


CAPTION_PATTERNS = {
    "table": re.compile(
        r"^\s*Table\s+([1-9]\d*)\b",
        re.IGNORECASE,
    ),
    "figure": re.compile(
        r"^\s*(?:Figure\s+|Fig(?:\.\s*|\s+))([1-9]\d*)\b",
        re.IGNORECASE,
    ),
}


NUMBER_SEQUENCE = (
    r"[1-9]\d*"
    r"(?:\s*(?:,?\s+and\s+|,?\s*&\s*|,\s*|[-–—]\s*)"
    r"[1-9]\d*)*"
    r"(?![\w]|\.\d)"
)


REFERENCE_PATTERNS = {
    "table": re.compile(
        rf"\bTables?\s+({NUMBER_SEQUENCE})",
        re.IGNORECASE,
    ),
    "figure": re.compile(
        rf"\b(?:Figures?\s+|Figs?(?:\.\s*|\s+))({NUMBER_SEQUENCE})",
        re.IGNORECASE,
    ),
}


MAX_REFERENCE_NUMBER = 1000


EXCLUDED_SECTIONS = {
    "references",
    "supplementary_materials",
}


def extract_reference_numbers(
    sequence: str,
) -> set[int]:

    numbers = set()

    parts = re.split(
        r"\s*(?:,|\band\b|&)\s*",
        sequence,
        flags=re.IGNORECASE,
    )

    for part in parts:

        part = part.strip()

        if not part:
            continue

        range_match = re.fullmatch(
            r"(\d+)\s*[-–—]\s*(\d+)",
            part,
        )

        if range_match:

            if any(len(part) > 4 for part in range_match.groups()):
                continue
            start = int(range_match.group(1))
            end = int(range_match.group(2))

            if 1 <= start <= end <= MAX_REFERENCE_NUMBER:

                numbers.update(
                    range(start, end + 1)
                )

        elif part.isascii() and part.isdigit() and len(part) <= 4:

            number = int(part)

            if 1 <= number <= MAX_REFERENCE_NUMBER:
                numbers.add(number)

    return numbers


def make_evidence(
    blocks: list[TextBlock],
) -> list[Evidence]:

    unique_blocks = {
        block.block_id: block
        for block in blocks
    }

    return [
        Evidence(
            block_id=block.block_id,
            quote=block.text,
            status=EvidenceStatus.NOT_VERIFIED,
        )
        for block in unique_blocks.values()
    ]


def check_consistency(
    manuscript: ManuscriptData,
    config: JournalConfig,
) -> CategoryAssessment:

    findings = []
    limitations = []

    captions = {
        "table": defaultdict(list),
        "figure": defaultdict(list),
    }

    references = {
        "table": defaultdict(list),
        "figure": defaultdict(list),
    }

    assessed_block_ids = []

    if not manuscript.text_blocks:

        return CategoryAssessment(
            category=AssessmentCategory.CONSISTENCY,
            status=AssessmentStatus.INSUFFICIENT_INFORMATION,
            summary="No text blocks available for screening.",
            limitations=[
                "Structural consistency requires "
                "extractable document blocks."
            ],
        )

    # --- COLLECT CAPTIONS AND REFERENCES ---

    for block in manuscript.text_blocks:

        if block.section in EXCLUDED_SECTIONS:
            continue

        if block.block_type == BlockType.UNKNOWN:

            limitations.append(
                "Unclassified blocks were excluded "
                "from structural consistency screening."
            )

            continue

        if block.block_type == BlockType.TABLE_CAPTION:

            kind = "table"

        elif block.block_type == BlockType.FIGURE_CAPTION:

            kind = "figure"

        else:

            kind = None

        if kind is not None:

            assessed_block_ids.append(block.block_id)

            match = CAPTION_PATTERNS[kind].match(
                block.text
            )

            if match:

                number_text = match.group(1)
                number = int(number_text) if len(number_text) <= 4 else MAX_REFERENCE_NUMBER + 1

                if number <= MAX_REFERENCE_NUMBER:

                    captions[kind][number].append(
                        block
                    )

                else:

                    limitations.append(
                        "Caption number exceeds "
                        "supported screening range."
                    )

            else:

                limitations.append(
                    "A classified caption could not "
                    "be parsed."
                )

            continue

        if block.block_type != BlockType.PARAGRAPH:
            continue

        assessed_block_ids.append(block.block_id)

        for kind, pattern in REFERENCE_PATTERNS.items():

            for match in pattern.finditer(block.text):

                numbers = extract_reference_numbers(
                    match.group(1)
                )

                if not numbers:

                    limitations.append(
                        "A reference number or range "
                        "could not be interpreted."
                    )

                for number in numbers:

                    references[kind][number].append(
                        block
                    )

    def add_finding(
        rule_id: str,
        severity: Severity,
        title: str,
        description: str,
        blocks: list[TextBlock],
    ) -> None:

        findings.append(
            Finding(
                finding_id=rule_id,
                category=AssessmentCategory.CONSISTENCY,
                severity=severity,
                title=title,
                description=description,
                evidence=make_evidence(blocks),
                recommended_action=(
                    "Verify numbering, captions and "
                    "references in the original "
                    "manuscript and associated files."
                ),
            )
        )

    # --- CONSISTENCY RULES ---

    for kind in ("table", "figure"):

        label = kind.capitalize()

        caption_numbers = set(captions[kind])
        reference_numbers = set(references[kind])

        duplicate_rule = (
            "CONS-001"
            if kind == "table"
            else "CONS-002"
        )

        gap_rule = (
            "CONS-003"
            if kind == "table"
            else "CONS-004"
        )

        missing_caption_rule = (
            "CONS-005"
            if kind == "table"
            else "CONS-006"
        )

        missing_reference_rule = (
            "CONS-007"
            if kind == "table"
            else "CONS-008"
        )

        # Duplicate caption numbers.

        for number in sorted(caption_numbers):

            blocks = captions[kind][number]

            if len(blocks) > 1:

                add_finding(
                    f"{duplicate_rule}-{number}",
                    Severity.MINOR,
                    f"Duplicate {kind} caption number",
                    (
                        f"{len(blocks)} captions were "
                        f"identified as {label} {number}."
                    ),
                    blocks,
                )

        # Missing numbers in caption sequence.

        if caption_numbers:

            expected_numbers = set(
                range(1, max(caption_numbers) + 1)
            )

            missing_numbers = (
                expected_numbers - caption_numbers
            )

            if missing_numbers:

                numbers_text = ", ".join(
                    str(number)
                    for number in sorted(missing_numbers)
                )

                evidence_blocks = [
                    block
                    for number in sorted(caption_numbers)
                    for block in captions[kind][number]
                ]

                add_finding(
                    gap_rule,
                    Severity.MINOR,
                    f"Gap in {kind} caption numbering",
                    (
                        "The following caption numbers "
                        f"were not identified: {numbers_text}."
                    ),
                    evidence_blocks,
                )

        # References without identified captions.

        for number in sorted(
            reference_numbers - caption_numbers
        ):

            add_finding(
                f"{missing_caption_rule}-{number}",
                Severity.MAJOR,
                f"{label} reference without identified caption",
                (
                    f"{label} {number} is referenced "
                    "in the extracted text, but no "
                    "corresponding caption was identified."
                ),
                references[kind][number],
            )

        # Captions without identified references.

        for number in sorted(
            caption_numbers - reference_numbers
        ):

            add_finding(
                f"{missing_reference_rule}-{number}",
                Severity.MINOR,
                f"{label} caption without identified reference",
                (
                    f"A caption for {label} {number} "
                    "was identified, but no corresponding "
                    "reference was found in the assessed "
                    "paragraphs."
                ),
                captions[kind][number],
            )

    # --- EXTRACTION LIMITATIONS ---

    limitations.extend(
        manuscript.extraction_warnings
    )

    limitations = list(
        dict.fromkeys(limitations)
    )

    if not assessed_block_ids:

        status = AssessmentStatus.INSUFFICIENT_INFORMATION

    elif findings:

        status = AssessmentStatus.ISSUES_DETECTED

    elif limitations:

        status = AssessmentStatus.INSUFFICIENT_INFORMATION

    else:

        status = AssessmentStatus.NO_ISSUES_DETECTED

    limitations.append(
        "Caption and reference matching is heuristic. "
        "Supplementary numbering, subfigures, complex "
        "cross-references and external files are not "
        "fully assessed."
    )

    return CategoryAssessment(
        category=AssessmentCategory.CONSISTENCY,
        status=status,
        summary=(
            "Structural consistency screening identified "
            f"{len(findings)} potential issues."
        ),
        findings=findings,
        assessed_block_ids=assessed_block_ids,
        limitations=limitations,
    )
