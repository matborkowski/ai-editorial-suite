"""Detailed presentation for server-generated synthetic fixtures only."""

from pathlib import Path
from tempfile import TemporaryDirectory

from examples.generate_benchmark import CASES, build_manuscript
from src.editorial_pipeline.journal_config import PROFILE_PATHS, load_journal_config
from src.editorial_pipeline.privacy_models import ProcessingRequest
from src.editorial_pipeline.privacy_policy import require_authorization
from src.editorial_pipeline.screening_pipeline import ScreeningPipeline
from src.editorial_pipeline.secure_pipeline import PipelineStatus


def screen_builtin_case(case_name: str, *, profile: str = "research_article"):
    """Select a trusted fixture by name; never accept uploaded bytes or paths."""
    case = next((item for item in CASES if item.filename == case_name), None)
    if case is None:
        raise ValueError("Unknown synthetic benchmark case.")

    config = load_journal_config(PROFILE_PATHS[profile])
    request = ProcessingRequest(classification="synthetic", mode="demo")
    require_authorization(request, config)

    with TemporaryDirectory(prefix="editorial_builtin_") as directory:
        path = Path(directory) / "manuscript.docx"
        build_manuscript(case).save(path)
        result = ScreeningPipeline().run(path, request, config)
        report = result.report
        if result.status != PipelineStatus.COMPLETED or report is None:
            raise RuntimeError("Built-in screening did not complete.")

        findings = [
            {
                "id": finding.finding_id,
                "category": finding.category.value,
                "severity": finding.severity.value,
                "title": finding.title,
                "description": finding.description,
                "recommended_action": finding.recommended_action,
                "evidence": [
                    {
                        "block_id": evidence.block_id,
                        "quote": evidence.quote,
                        "status": evidence.status.value,
                    }
                    for evidence in finding.evidence
                ],
            }
            for assessment in report.assessments
            for finding in assessment.findings
        ]
        return {
            "summary": result.to_summary(),
            "severity_counts": report.severity_counts,
            "findings": findings,
            "scientific_issues_not_assessed": case.scientific_issues,
        }
