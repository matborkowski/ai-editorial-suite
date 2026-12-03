
from hashlib import sha256
import json
from uuid import uuid4

from src.editorial_pipeline.screening_models import (
    AssessmentCategory,
    AssessmentStatus,
    CategoryAssessment,
    JournalConfig,
    ManuscriptData,
    ScreeningReport,
    ReportProvenance,
)

from src.editorial_pipeline.screening.completeness import (
    check_completeness,
)

from src.editorial_pipeline.screening.consistency import (
    check_consistency,
)

from src.editorial_pipeline.screening.formal_requirements import (
    check_formal_requirements,
)


def merge_assessments(
    assessments: list[CategoryAssessment],
) -> CategoryAssessment:

    if not assessments:
        raise ValueError("No assessments to merge")

    category = assessments[0].category

    if any(
        assessment.category != category
        for assessment in assessments
    ):
        raise ValueError(
            "Cannot merge different assessment categories"
        )

    findings = []
    limitations = []
    assessed_block_ids = []
    summaries = []

    for assessment in assessments:

        findings.extend(assessment.findings)

        limitations.extend(
            assessment.limitations
        )

        assessed_block_ids.extend(
            assessment.assessed_block_ids
        )

        if assessment.summary:
            summaries.append(assessment.summary)

    statuses = {
        assessment.status
        for assessment in assessments
    }

    if AssessmentStatus.ISSUES_DETECTED in statuses:

        status = AssessmentStatus.ISSUES_DETECTED

    elif (
        AssessmentStatus.INSUFFICIENT_INFORMATION
        in statuses
    ):

        status = AssessmentStatus.INSUFFICIENT_INFORMATION

    elif AssessmentStatus.NOT_ASSESSED in statuses:

        status = AssessmentStatus.NOT_ASSESSED

    elif AssessmentStatus.NO_ISSUES_DETECTED in statuses:

        status = AssessmentStatus.NO_ISSUES_DETECTED

    else:

        status = AssessmentStatus.NOT_APPLICABLE

    return CategoryAssessment(
        category=category,
        status=status,
        summary=" ".join(summaries),
        findings=findings,
        assessed_block_ids=list(
            dict.fromkeys(assessed_block_ids)
        ),
        limitations=list(
            dict.fromkeys(limitations)
        ),
    )


DETERMINISTIC_ENGINE_VERSION = "0.2.1"


def journal_config_digest(config: JournalConfig) -> str:
    canonical = json.dumps(
        config.model_dump(mode="json"), sort_keys=True,
        separators=(",", ":"), ensure_ascii=False,
    )
    return sha256(canonical.encode("utf-8")).hexdigest()


class DeterministicScreeningEngine:

    """
    Rule-based editorial screening.

    Does not invoke language models or external APIs.
    """

    def run(
        self,
        manuscript: ManuscriptData,
        config: JournalConfig,
    ) -> ScreeningReport:

        completeness = check_completeness(
            manuscript,
            config,
        )

        formal_requirements = check_formal_requirements(
            manuscript,
            config,
        )

        consistency = check_consistency(
            manuscript,
            config,
        )

        merged_completeness = merge_assessments(
            [
                completeness,
                formal_requirements,
            ]
        )

        completed_assessments = {
            AssessmentCategory.COMPLETENESS:
                merged_completeness,
            AssessmentCategory.CONSISTENCY:
                consistency,
        }

        assessments = []

        for category in AssessmentCategory:

            if category in completed_assessments:

                assessments.append(
                    completed_assessments[category]
                )

            else:

                assessments.append(
                    CategoryAssessment(
                        category=category,
                        status=AssessmentStatus.NOT_ASSESSED,
                        summary=(
                            "This category was not evaluated "
                            "by the deterministic engine."
                        ),
                        limitations=[
                            "Scientific interpretation "
                            "requires further assessment."
                        ],
                    )
                )

        total_findings = sum(
            len(assessment.findings)
            for assessment in assessments
        )

        limitations = [
            "Only deterministic editorial checks "
            "were performed.",
            "Scientific validity was not established.",
            "Extraction and classification may be incomplete.",
            "All findings require human verification.",
        ]

        limitations.extend(
            manuscript.extraction_warnings
        )

        return ScreeningReport(
            report_id=str(uuid4()),
            manuscript_id=manuscript.manuscript_id,
            manuscript_title=manuscript.title,
            journal_name=config.journal_name,
            provenance=ReportProvenance(
                engine_version=DETERMINISTIC_ENGINE_VERSION,
                journal_config_sha256=journal_config_digest(config),
            ),
            assessments=assessments,
            summary=(
                f"Deterministic screening generated "
                f"{total_findings} findings. "
                "Scope, methodology and statistics "
                "were not assessed."
            ),
            limitations=list(
                dict.fromkeys(limitations)
            ),
            human_verification_required=True,
        )
