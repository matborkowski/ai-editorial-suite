import re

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
)
from src.ingestion.docx_parser_v2 import (
    TABLE_CELL_SEPARATOR,
    normalize_heading,
    recognize_section,
)

SECTION_EQUIVALENTS = {
    "results": (
        "results",
        "results_and_discussion",
    ),
    "discussion": (
        "discussion",
        "results_and_discussion",
    ),
}


def count_words(text: str) -> int:
    """Count words using a reproducible screening rule."""

    return len(
        re.findall(
            r"\b\w+(?:[-'’]\w+)*\b",
            text,
        )
    )


def normalize_required_section(name: str) -> str:

    normalized = normalize_heading(name.replace("_", " "))

    return recognize_section(normalized) or normalized.replace(" ", "_")


def find_matching_sections(
    required_section: str,
    available_sections: dict[str, str],
) -> list[str]:

    candidates = SECTION_EQUIVALENTS.get(
        required_section,
        (required_section,),
    )

    return [candidate for candidate in candidates if candidate in available_sections]


def _structure_only_sections(manuscript: ManuscriptData) -> set[str]:
    """Keep structural blocks as evidence without counting them as body text."""
    represented: set[str] = set()
    populated: set[str] = set()
    for block in manuscript.text_blocks:
        section = block.section
        if section is None or section in populated:
            continue
        represented.add(section)
        if block.block_type == BlockType.HEADING:
            continue
        text = block.text
        if block.block_type == BlockType.TABLE:
            text = text.replace(TABLE_CELL_SEPARATOR, "")
        if text.strip():
            populated.add(section)
    # Sections without assigned blocks retain the section-text check.
    return represented - populated


def collect_section_evidence(
    manuscript: ManuscriptData,
    section: str,
) -> list[Evidence]:

    return [
        Evidence(
            block_id=block.block_id,
            quote=block.text[:240],
            status=EvidenceStatus.NOT_VERIFIED,
        )
        for block in manuscript.text_blocks
        if block.section == section
    ]


def check_completeness(
    manuscript: ManuscriptData,
    config: JournalConfig,
) -> CategoryAssessment:

    findings = []

    def add_finding(
        rule_id: str,
        severity: Severity,
        title: str,
        description: str,
        action: str,
        evidence: list[Evidence] | None = None,
    ) -> None:

        findings.append(
            Finding(
                finding_id=rule_id,
                category=AssessmentCategory.COMPLETENESS,
                severity=severity,
                title=title,
                description=description,
                recommended_action=action,
                evidence=evidence or [],
            )
        )

    assessed_block_ids = [block.block_id for block in manuscript.text_blocks]

    if not manuscript.full_text.strip() and not any(
        block.text.strip() for block in manuscript.text_blocks
    ):
        return CategoryAssessment(
            category=AssessmentCategory.COMPLETENESS,
            status=AssessmentStatus.INSUFFICIENT_INFORMATION,
            summary="No extractable manuscript text available.",
            assessed_block_ids=assessed_block_ids,
            limitations=[
                "Completeness cannot be evaluated "
                "without extractable manuscript content."
            ],
        )

    # --- TITLE ---

    if not manuscript.title.strip():
        add_finding(
            rule_id="COMP-001",
            severity=Severity.MAJOR,
            title="Manuscript title not identified",
            description=("No title was identified in the extracted manuscript data."),
            action=("Verify the title in the original document."),
        )

    # --- ABSTRACT ---

    abstract = manuscript.abstract.strip()

    if not abstract and config.abstract_required:
        add_finding(
            rule_id="COMP-002",
            severity=Severity.MAJOR,
            title="Abstract not identified",
            description=(
                "No abstract was identified in the extracted manuscript data."
            ),
            action=("Verify whether the manuscript contains the required abstract."),
        )

    elif abstract:
        word_count = count_words(abstract)

        if (
            config.min_abstract_words is not None
            and word_count < config.min_abstract_words
        ):
            add_finding(
                rule_id="COMP-003",
                severity=Severity.MINOR,
                title="Abstract below minimum length",
                description=(
                    f"The extracted abstract contains "
                    f"{word_count} words. "
                    f"The configured minimum is "
                    f"{config.min_abstract_words} words."
                ),
                action=("Verify the abstract word count against journal requirements."),
                evidence=collect_section_evidence(
                    manuscript,
                    "abstract",
                ),
            )

        if (
            config.max_abstract_words is not None
            and word_count > config.max_abstract_words
        ):
            add_finding(
                rule_id="COMP-004",
                severity=Severity.MINOR,
                title="Abstract exceeds maximum length",
                description=(
                    f"The extracted abstract contains "
                    f"{word_count} words. "
                    f"The configured maximum is "
                    f"{config.max_abstract_words} words."
                ),
                action=("Verify the abstract word count against journal requirements."),
                evidence=collect_section_evidence(
                    manuscript,
                    "abstract",
                ),
            )

    # --- KEYWORDS ---

    if config.keywords_required and not any(
        keyword.strip() for keyword in manuscript.keywords
    ):
        add_finding(
            rule_id="COMP-005",
            severity=Severity.MINOR,
            title="Keywords not identified",
            description=(
                "No keywords were identified in the extracted manuscript data."
            ),
            action=(
                "Verify whether keywords are required "
                "and present in the original document."
            ),
        )

    # --- REQUIRED SECTIONS ---

    required_sections = list(
        dict.fromkeys(
            normalize_required_section(section)
            for section in config.required_sections
            if section.strip()
        )
    )

    structure_only = _structure_only_sections(manuscript)
    for section in required_sections:
        matches = find_matching_sections(
            section,
            manuscript.sections,
        )

        if not matches:
            add_finding(
                rule_id=f"COMP-006-{section.upper()}",
                severity=Severity.MAJOR,
                title="Required section not identified",
                description=(
                    f"The required section '{section}' "
                    "was not identified in the "
                    "extracted manuscript structure."
                ),
                action=(
                    "Verify the original manuscript "
                    "and applicable journal requirements."
                ),
            )

            continue

        if not any(
            name not in structure_only and manuscript.sections[name].strip()
            for name in matches
        ):
            evidence = [
                item
                for name in matches
                for item in collect_section_evidence(
                    manuscript,
                    name,
                )
            ]

            add_finding(
                rule_id=f"COMP-007-{section.upper()}",
                severity=Severity.MAJOR,
                title="Required section has no extracted content",
                description=(
                    f"The required section '{section}' "
                    "was identified, but no section "
                    "content was extracted."
                ),
                action=(
                    "Inspect the original document to verify section completeness."
                ),
                evidence=evidence,
            )

    # --- EXTRACTION LIMITATIONS ---

    for index, warning in enumerate(
        dict.fromkeys(manuscript.extraction_warnings),
        start=1,
    ):
        add_finding(
            rule_id=f"COMP-008-{index:03d}",
            severity=Severity.INFO,
            title="Document extraction limitation",
            description=warning,
            action=(
                "Inspect the original manuscript before interpreting screening results."
            ),
        )

    # --- ASSESSMENT STATUS ---

    substantive_findings = [
        finding for finding in findings if finding.severity != Severity.INFO
    ]

    if substantive_findings:
        status = AssessmentStatus.ISSUES_DETECTED

    elif manuscript.extraction_warnings:
        status = AssessmentStatus.INSUFFICIENT_INFORMATION

    else:
        status = AssessmentStatus.NO_ISSUES_DETECTED

    return CategoryAssessment(
        category=AssessmentCategory.COMPLETENESS,
        status=status,
        summary=(
            f"Completeness screening generated "
            f"{len(substantive_findings)} potential issues "
            f"and {len(findings) - len(substantive_findings)} "
            f"informational findings."
        ),
        findings=findings,
        assessed_block_ids=assessed_block_ids,
        limitations=list(manuscript.extraction_warnings),
    )
