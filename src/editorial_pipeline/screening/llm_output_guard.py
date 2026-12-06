"""Heuristic source-reproduction guard for validated offline LLM responses.

This is not a data-loss prevention system. It detects contiguous normalized
text overlap, not paraphrases, short disclosures or encoded information.
"""

from collections.abc import Iterator
from unicodedata import normalize

from src.editorial_pipeline.screening.llm_models import LLMAssessmentResponse
from src.editorial_pipeline.screening.llm_request import MethodologyRequest

MIN_OVERLAP_CHARACTERS = 80
MAX_NORMALIZED_CHARACTERS = 512 * 1024


class LLMOutputRejected(ValueError):
    """Sanitized rejection; never include source or response text."""


def _normalized_parts(parts: Iterator[str]) -> str:
    """Ignore case, compatibility forms, whitespace and punctuation."""
    normalized = []
    total = 0
    for part in parts:
        value = "".join(
            char for char in normalize("NFKC", part).casefold() if char.isalnum()
        )
        total += len(value)
        if total > MAX_NORMALIZED_CHARACTERS:
            raise LLMOutputRejected("Normalized text limit exceeded")
        normalized.append(value)
    return "".join(normalized)


def _source_parts(request: MethodologyRequest) -> Iterator[str]:
    for block in request.source_data.blocks:
        yield block.text
    yield from request.source_data.extraction_warnings


def _response_parts(response: LLMAssessmentResponse) -> Iterator[str]:
    yield response.summary
    for finding in response.findings:
        yield finding.title
        yield finding.description
        for reference in finding.source_references:
            yield reference.rationale
        yield finding.recommended_action
    yield from response.limitations


class LLMOutputGuard:
    """Reject long exact overlap after Unicode and alphanumeric normalization."""

    def validate(
        self, response: LLMAssessmentResponse, request: MethodologyRequest
    ) -> None:
        # The integration validates both models before reaching this boundary.
        # Joining fields also detects contiguous copying split across fields.
        source = _normalized_parts(_source_parts(request))
        output = _normalized_parts(_response_parts(response))
        width = MIN_OVERLAP_CHARACTERS
        if len(source) < width or len(output) < width:
            return

        source_windows = {
            source[index : index + width]
            for index in range(len(source) - width + 1)
        }
        if any(
            output[index : index + width] in source_windows
            for index in range(len(output) - width + 1)
        ):
            raise LLMOutputRejected("Potential source text reproduction")
