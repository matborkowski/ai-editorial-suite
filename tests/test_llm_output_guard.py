import pytest

from src.editorial_pipeline.screening.context_builder import AssessmentContext
from src.editorial_pipeline.screening.llm_models import (
    LLMAssessmentResponse,
    LLMFinding,
    LLMSourceReference,
)
from src.editorial_pipeline.screening.llm_output_guard import (
    LLMOutputGuard,
    LLMOutputRejected,
)
from src.editorial_pipeline.screening.llm_request import build_methodology_request
from src.editorial_pipeline.screening_models import (
    AssessmentStatus,
    BlockType,
    Severity,
    TextBlock,
)

SOURCE = (
    "Synthetic calibration specimens were prepared independently from three "
    "different batches before the instrument response was measured under "
    "controlled temperature conditions."
)


def envelope(*texts, warnings=()):
    return build_methodology_request(
        AssessmentContext(
            assessment="methodology",
            manuscript_id="SYNTHETIC",
            blocks=tuple(
                TextBlock(
                    block_id=f"B{index}",
                    section="methods",
                    block_type=BlockType.PARAGRAPH,
                    text=text,
                )
                for index, text in enumerate(texts, 1)
            ),
            extraction_warnings=warnings,
        )
    )


def response(**updates):
    values = {
        "status": AssessmentStatus.NO_ISSUES_DETECTED,
        "assessed_block_ids": ("B1",),
    }
    return LLMAssessmentResponse(**(values | updates))


@pytest.mark.parametrize(
    "text",
    [
        SOURCE,
        SOURCE.upper(),
        SOURCE.replace(" ", " \n-- "),
        "".join(
            chr(ord(char) + 0xFEE0) if "!" <= char <= "~" else char
            for char in SOURCE
        ),
    ],
)
def test_rejects_normalized_source_copy(text):
    with pytest.raises(LLMOutputRejected, match="Potential source text reproduction"):
        LLMOutputGuard().validate(response(summary=text), envelope(SOURCE))


@pytest.mark.parametrize(
    "field",
    ["title", "description", "recommended_action", "rationale", "limitations"],
)
def test_checks_every_free_text_field(field):
    reference = LLMSourceReference(
        block_id="B1",
        start_offset=0,
        end_offset=1,
        rationale=SOURCE if field == "rationale" else "Check source.",
    )
    fields = {
        "title": "Synthetic issue",
        "description": "Check the procedure.",
        "recommended_action": "Clarify.",
    }
    if field in fields:
        fields[field] = SOURCE
    finding = LLMFinding(
        severity=Severity.MINOR, source_references=(reference,), **fields
    )
    result = response(
        status=AssessmentStatus.ISSUES_DETECTED,
        findings=(finding,),
        limitations=(SOURCE,) if field == "limitations" else (),
    )
    with pytest.raises(LLMOutputRejected):
        LLMOutputGuard().validate(result, envelope(SOURCE))


def test_rejects_copy_split_across_output_fields():
    result = response(summary=SOURCE[:65], limitations=(SOURCE[65:],))
    with pytest.raises(LLMOutputRejected):
        LLMOutputGuard().validate(result, envelope(SOURCE))


def test_rejects_copy_spanning_source_blocks():
    with pytest.raises(LLMOutputRejected):
        LLMOutputGuard().validate(
            response(summary=SOURCE), envelope(SOURCE[:65], SOURCE[65:])
        )


def test_rejects_copy_from_extraction_warning():
    with pytest.raises(LLMOutputRejected):
        LLMOutputGuard().validate(
            response(summary=SOURCE), envelope("Short text.", warnings=(SOURCE,))
        )


def test_allows_short_technical_terms_and_paraphrase():
    result = response(
        summary="Calibration specimens require a clearer description of preparation."
    )
    LLMOutputGuard().validate(result, envelope(SOURCE))


def test_short_source_does_not_trigger_long_overlap_rule():
    LLMOutputGuard().validate(response(summary="ICP-MS"), envelope("ICP-MS"))


def test_threshold_boundary():
    LLMOutputGuard().validate(response(summary="a" * 79), envelope("a" * 80))
    with pytest.raises(LLMOutputRejected):
        LLMOutputGuard().validate(response(summary="a" * 80), envelope("a" * 80))


def test_rejection_does_not_expose_source_text():
    with pytest.raises(LLMOutputRejected) as exc:
        LLMOutputGuard().validate(response(summary=SOURCE), envelope(SOURCE))
    assert SOURCE not in str(exc.value)


@pytest.mark.parametrize("large_source", [True, False])
def test_normalized_size_limit(monkeypatch, large_source):
    monkeypatch.setattr(
        "src.editorial_pipeline.screening.llm_output_guard.MAX_NORMALIZED_CHARACTERS",
        100,
    )
    source = "a" * 101 if large_source else "Short synthetic source."
    output = "Short response." if large_source else "b" * 101
    with pytest.raises(LLMOutputRejected, match="Normalized text limit exceeded"):
        LLMOutputGuard().validate(response(summary=output), envelope(source))
