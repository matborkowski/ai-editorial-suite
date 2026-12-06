"""Explicit projection of built-in methodology simulations for the local UI."""

from pathlib import Path
from tempfile import TemporaryDirectory

from examples.benchmark_methodology import (
    EXCLUDED,
    SOURCE,
    build_document,
    build_response,
)
from src.editorial_pipeline.journal_config import load_journal_config
from src.editorial_pipeline.privacy_models import ProcessingRequest
from src.editorial_pipeline.screening.context_builder import build_methodology_context
from src.editorial_pipeline.screening.llm_provider import FakeLLMProvider
from src.editorial_pipeline.screening_models import AssessmentCategory
from src.editorial_pipeline.screening_pipeline import ScreeningPipeline
from src.editorial_pipeline.secure_pipeline import PipelineStatus
from src.ingestion.docx_parser_v2 import extract_manuscript

SCENARIOS = (
    "valid_reference",
    "missing_information",
    "no_issues",
    "invalid_offset",
    "copied_source",
)


def screen_builtin_methodology(case_id: str) -> dict:
    """Only fixed scenarios; no user-supplied paths, bytes or provider."""
    if type(case_id) is not str or case_id not in SCENARIOS:
        raise ValueError("Unknown methodology simulation scenario.")

    with TemporaryDirectory(prefix="editorial_methodology_") as directory:
        path = Path(directory) / "synthetic.docx"
        build_document(path)
        extracted = extract_manuscript(path)
        source_id = next(
            block.block_id for block in extracted.text_blocks if block.text == SOURCE
        )
        excluded_id = next(
            block.block_id for block in extracted.text_blocks if block.text == EXCLUDED
        )
        assessed_ids = build_methodology_context(extracted).block_ids
        provider = FakeLLMProvider(
            build_response(case_id, source_id, excluded_id, assessed_ids)
        )
        result = ScreeningPipeline(methodology_provider=provider).run(
            path,
            ProcessingRequest(classification="synthetic", mode="demo"),
            load_journal_config(),
        )

    if (
        result.status not in {PipelineStatus.COMPLETED, PipelineStatus.PARTIAL}
        or result.report is None
    ):
        raise RuntimeError("Built-in methodology screening failed.")

    assessment = next(
        item
        for item in result.report.assessments
        if item.category == AssessmentCategory.METHODOLOGY
    )
    return {
        "summary": result.to_summary(),
        "partial": result.status == PipelineStatus.PARTIAL,
        "error_code": (
            result.methodology_error_code.value
            if result.methodology_error_code is not None
            else None
        ),
        "methodology_status": assessment.status.value,
        "assessment_summary": assessment.summary,
        "limitations": tuple(assessment.limitations),
        "provenance": (
            assessment.provenance.model_dump()
            if assessment.provenance is not None
            else None
        ),
        "findings": [
            {
                "id": finding.finding_id,
                "severity": finding.severity.value,
                "finding_kind": finding.finding_kind,
                "title": finding.title,
                "description": finding.description,
                "recommended_action": finding.recommended_action,
                "references": [
                    {
                        "block_id": ref.block_id,
                        "start_offset": ref.start_offset,
                        "end_offset": ref.end_offset,
                        "rationale": ref.rationale,
                        "status": ref.status.value,
                    }
                    for ref in finding.source_references
                ],
            }
            for finding in assessment.findings
        ],
    }
