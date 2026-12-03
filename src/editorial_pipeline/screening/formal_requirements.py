
from collections import Counter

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

from src.editorial_pipeline.screening.completeness import (
    count_words,
)


def normalize_keyword(keyword: str) -> str:

    return " ".join(
        keyword.casefold().split()
    )


def check_formal_requirements(
    manuscript: ManuscriptData,
    config: JournalConfig,
) -> CategoryAssessment:

    findings = []
    limitations = []
    assessed_block_ids = []

    checks_performed = 0

    def collect_evidence(
        field: str,
    ) -> list[Evidence]:

        evidence = []

        for block in manuscript.text_blocks:

            matches = (
                (
                    field == "title"
                    and block.block_type == BlockType.TITLE
                )
                or (
                    field == "keywords"
                    and block.section == "keywords"
                )
            )

            if matches:

                assessed_block_ids.append(
                    block.block_id
                )

                evidence.append(
                    Evidence(
                        block_id=block.block_id,
                        quote=block.text[:240],
                        status=EvidenceStatus.NOT_VERIFIED,
                    )
                )

        return evidence

    def add_finding(
        rule_id: str,
        title: str,
        description: str,
        evidence: list[Evidence],
    ) -> None:

        findings.append(
            Finding(
                finding_id=rule_id,
                category=AssessmentCategory.COMPLETENESS,
                severity=Severity.MINOR,
                title=title,
                description=description,
                evidence=evidence,
                recommended_action=(
                    "Verify the original manuscript "
                    "against journal author guidelines."
                ),
            )
        )

    title = manuscript.title.strip()

    keywords = [
        keyword.strip()
        for keyword in manuscript.keywords
        if keyword.strip()
    ]

    # --- TITLE LENGTH ---

    if config.max_title_words is not None:

        if title:

            checks_performed += 1

            title_evidence = collect_evidence(
                "title"
            )

            word_count = count_words(title)

            if word_count > config.max_title_words:

                add_finding(
                    "FORM-001",
                    "Title exceeds maximum length",
                    (
                        f"The extracted title contains "
                        f"{word_count} words. "
                        f"The configured maximum is "
                        f"{config.max_title_words} words."
                    ),
                    title_evidence,
                )

        else:

            limitations.append(
                "Title length could not be evaluated."
            )

    # --- KEYWORD REQUIREMENTS ---

    keyword_checks_enabled = (
        config.min_keywords is not None
        or config.max_keywords is not None
        or config.unique_keywords_required
    )

    if keyword_checks_enabled:

        if keywords:

            keyword_evidence = collect_evidence(
                "keywords"
            )

            keyword_count = len(keywords)

            if config.min_keywords is not None:

                checks_performed += 1

                if keyword_count < config.min_keywords:

                    add_finding(
                        "FORM-002",
                        "Keyword count below minimum",
                        (
                            f"{keyword_count} keywords "
                            "were extracted. "
                            f"The configured minimum is "
                            f"{config.min_keywords}."
                        ),
                        keyword_evidence,
                    )

            if config.max_keywords is not None:

                checks_performed += 1

                if keyword_count > config.max_keywords:

                    add_finding(
                        "FORM-003",
                        "Keyword count exceeds maximum",
                        (
                            f"{keyword_count} keywords "
                            "were extracted. "
                            f"The configured maximum is "
                            f"{config.max_keywords}."
                        ),
                        keyword_evidence,
                    )

            if config.unique_keywords_required:

                checks_performed += 1

                counts = Counter(
                    normalize_keyword(keyword)
                    for keyword in keywords
                )

                duplicates = sorted(
                    keyword
                    for keyword, count in counts.items()
                    if count > 1
                )

                if duplicates:

                    add_finding(
                        "FORM-004",
                        "Duplicate keywords identified",
                        (
                            "Repeated keywords were "
                            "identified: "
                            + ", ".join(duplicates)
                            + "."
                        ),
                        keyword_evidence,
                    )

        else:

            limitations.append(
                "Keyword requirements could not be "
                "evaluated because no keywords "
                "were extracted."
            )

    # --- ASSESSMENT STATUS ---

    if findings:

        status = AssessmentStatus.ISSUES_DETECTED

    elif limitations:

        status = AssessmentStatus.INSUFFICIENT_INFORMATION

    elif checks_performed == 0:

        status = AssessmentStatus.NOT_APPLICABLE

    else:

        status = AssessmentStatus.NO_ISSUES_DETECTED

    return CategoryAssessment(
        category=AssessmentCategory.COMPLETENESS,
        status=status,
        summary=(
            f"Formal screening performed "
            f"{checks_performed} configured checks "
            f"and identified {len(findings)} "
            "potential issues."
        ),
        findings=findings,
        assessed_block_ids=list(
            dict.fromkeys(assessed_block_ids)
        ),
        limitations=limitations,
    )
