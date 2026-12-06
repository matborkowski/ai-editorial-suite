"""Run a synthetic, offline methodology integration benchmark.

This is a technical contract benchmark, not an evaluation of LLM reasoning.
Every provider response is predefined; no scientific accuracy metrics apply.
"""

from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory

from docx import Document

from src.editorial_pipeline.journal_config import load_journal_config
from src.editorial_pipeline.privacy_models import ProcessingRequest
from src.editorial_pipeline.screening.context_builder import build_methodology_context
from src.editorial_pipeline.screening.llm_models import (
    LLMAssessmentResponse,
    LLMFinding,
    LLMSourceReference,
)
from src.editorial_pipeline.screening.llm_provider import FakeLLMProvider
from src.editorial_pipeline.screening_models import (
    AssessmentCategory,
    AssessmentStatus,
    EvidenceStatus,
    Severity,
)
from src.editorial_pipeline.screening_pipeline import ScreeningPipeline
from src.editorial_pipeline.secure_pipeline import PipelineStatus
from src.ingestion.docx_parser_v2 import extract_manuscript

SOURCE = (
    "One model sample was measured repeatedly using an instrumental procedure. "
    "The repeated measurements were treated as independent experimental units."
)
EXCLUDED = "No external funding was received."


@dataclass(frozen=True)
class MethodologyCase:
    case_id: str
    expected_status: PipelineStatus
    expected_assessment: AssessmentStatus
    expected_findings: int
    expected_references: int
    expected_calls: int
    expected_simulated: bool


CASES = (
    MethodologyCase(
        "no_issues",
        PipelineStatus.COMPLETED,
        AssessmentStatus.NO_ISSUES_DETECTED,
        0,
        0,
        1,
        True,
    ),
    MethodologyCase(
        "valid_reference",
        PipelineStatus.COMPLETED,
        AssessmentStatus.ISSUES_DETECTED,
        1,
        1,
        1,
        True,
    ),
    MethodologyCase(
        "missing_information",
        PipelineStatus.COMPLETED,
        AssessmentStatus.INSUFFICIENT_INFORMATION,
        1,
        0,
        1,
        True,
    ),
    MethodologyCase(
        "unknown_reference",
        PipelineStatus.PARTIAL,
        AssessmentStatus.NOT_ASSESSED,
        0,
        0,
        1,
        False,
    ),
    MethodologyCase(
        "invalid_offset",
        PipelineStatus.PARTIAL,
        AssessmentStatus.NOT_ASSESSED,
        0,
        0,
        1,
        False,
    ),
    MethodologyCase(
        "excluded_reference",
        PipelineStatus.PARTIAL,
        AssessmentStatus.NOT_ASSESSED,
        0,
        0,
        1,
        False,
    ),
    MethodologyCase(
        "copied_source",
        PipelineStatus.PARTIAL,
        AssessmentStatus.NOT_ASSESSED,
        0,
        0,
        1,
        False,
    ),
    MethodologyCase(
        "public_denied",
        PipelineStatus.PARTIAL,
        AssessmentStatus.NOT_ASSESSED,
        0,
        0,
        0,
        False,
    ),
)


@dataclass(frozen=True)
class BenchmarkResult:
    case_id: str
    checks: tuple[tuple[str, bool], ...]

    @property
    def passed(self) -> bool:
        return all(value for _, value in self.checks)


def build_document(path: Path) -> None:
    doc = Document()
    doc.add_heading("Synthetic methodology contract fixture", level=0)
    doc.add_heading("Materials and Methods", level=1)
    doc.add_paragraph(SOURCE)
    doc.add_heading("Funding", level=1)
    doc.add_paragraph(EXCLUDED)
    doc.save(path)


def build_response(
    case_id: str, source_id: str, excluded_id: str, assessed_ids: tuple[str, ...]
) -> LLMAssessmentResponse:
    if case_id in {"no_issues", "public_denied"}:
        return LLMAssessmentResponse(
            status=AssessmentStatus.NO_ISSUES_DETECTED,
            assessed_block_ids=assessed_ids,
            summary="Predefined response for contract testing only.",
        )
    if case_id == "copied_source":
        return LLMAssessmentResponse(
            status=AssessmentStatus.NO_ISSUES_DETECTED,
            assessed_block_ids=(source_id,),
            summary=SOURCE.upper(),
        )

    if case_id == "missing_information":
        return LLMAssessmentResponse(
            status=AssessmentStatus.INSUFFICIENT_INFORMATION,
            assessed_block_ids=(source_id,),
            findings=(
                LLMFinding(
                    severity=Severity.MINOR,
                    finding_kind="missing_information",
                    title="Unclear study design",
                    description="The number of independent units is unclear.",
                    recommended_action="Clarify the experimental design.",
                ),
            ),
            limitations=("The simulated response has no specific source pointer.",),
        )

    reference_id = {
        "unknown_reference": "UNSUPPLIED",
        "excluded_reference": excluded_id,
    }.get(case_id, source_id)
    start = SOURCE.index("The repeated measurements")
    end = len(SOURCE) + 1 if case_id == "invalid_offset" else len(SOURCE)
    if case_id == "excluded_reference":
        start, end = 0, len(EXCLUDED)
    return LLMAssessmentResponse(
        status=AssessmentStatus.ISSUES_DETECTED,
        assessed_block_ids=(reference_id,),
        findings=(
            LLMFinding(
                severity=Severity.MAJOR,
                title="Possible pseudoreplication",
                description="Repeated readings do not establish independent sampling.",
                recommended_action="Review the definition of the experimental unit.",
                source_references=(
                    LLMSourceReference(
                        block_id=reference_id,
                        start_offset=start,
                        end_offset=end,
                        rationale="Review this methodological passage.",
                    ),
                ),
            ),
        ),
    )


def run_case(case: MethodologyCase) -> BenchmarkResult:
    """Compare actual pipeline behavior with the fixed contract expectations."""
    with TemporaryDirectory(prefix="methodology_benchmark_") as directory:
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
            build_response(case.case_id, source_id, excluded_id, assessed_ids)
        )
        request = (
            ProcessingRequest(classification="public", processing_authorized=True)
            if case.case_id == "public_denied"
            else ProcessingRequest(classification="synthetic")
        )
        config = load_journal_config()
        baseline = ScreeningPipeline().run(path, request, config)
        result = ScreeningPipeline(methodology_provider=provider).run(
            path, request, config
        )

    checks = [
        ("baseline_completed", baseline.status == PipelineStatus.COMPLETED),
        ("pipeline_status", result.status == case.expected_status),
        ("provider_calls", provider.call_count == case.expected_calls),
    ]
    if result.report is None or baseline.report is None:
        checks.append(("reports_available", False))
        return BenchmarkResult(case.case_id, tuple(checks))

    assessment = next(
        item
        for item in result.report.assessments
        if item.category == AssessmentCategory.METHODOLOGY
    )
    refs = [
        reference
        for finding in assessment.findings
        for reference in finding.source_references
    ]
    summary = result.to_summary().model_dump()
    checks.extend(
        [
            ("methodology_status", assessment.status == case.expected_assessment),
            (
                "methodology_findings",
                len(assessment.findings) == case.expected_findings,
            ),
            ("source_references", len(refs) == case.expected_references),
            (
                "reference_verification",
                all(ref.status == EvidenceStatus.VERIFIED for ref in refs),
            ),
            (
                "no_source_quotes",
                all(not item.evidence for item in assessment.findings),
            ),
            (
                "provenance",
                (assessment.provenance is not None) == case.expected_simulated,
            ),
            (
                "summary_label",
                summary.get("methodology_simulated", False) == case.expected_simulated,
            ),
            (
                "deterministic_results_preserved",
                [
                    a
                    for a in result.report.assessments
                    if a.category != AssessmentCategory.METHODOLOGY
                ]
                == [
                    a
                    for a in baseline.report.assessments
                    if a.category != AssessmentCategory.METHODOLOGY
                ],
            ),
            (
                "aggregate_count",
                summary["total_findings"]
                == baseline.report.total_findings + case.expected_findings,
            ),
            ("human_review", result.report.human_verification_required is True),
            (
                "no_source_in_summary",
                SOURCE not in result.to_summary().model_dump_json(),
            ),
            (
                "context_minimization",
                provider.last_request is None
                or excluded_id
                not in {
                    block.block_id for block in provider.last_request.source_data.blocks
                },
            ),
        ]
    )
    return BenchmarkResult(case.case_id, tuple(checks))


def main() -> int:
    print("OFFLINE METHODOLOGY CONTRACT BENCHMARK (simulated; not scientific accuracy)")
    results = [run_case(case) for case in CASES]
    for result in results:
        failed = ", ".join(name for name, value in result.checks if not value)
        print(f"{result.case_id}: {'PASS' if result.passed else 'FAIL'}")
        if failed:
            print(f"  Failed checks: {failed}")
    passed = sum(result.passed for result in results)
    print(f"Scenarios passed: {passed}/{len(results)}")
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
