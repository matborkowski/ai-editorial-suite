"""Assessment-specific manuscript context selection for future LLM modules.

This module performs no network access and never expands the selection to
ManuscriptData.full_text. It preserves source block identifiers for evidence
traceability.
"""
from pydantic import BaseModel, ConfigDict, Field

from src.editorial_pipeline.screening_models import (
    BlockType,
    ManuscriptData,
    TextBlock,
)


METHODOLOGY_SECTIONS = frozenset({
    "abstract",
    "introduction",
    "background",
    "materials",
    "methods",
    "results",
    "discussion",
    "results_and_discussion",
    "conclusion",
})


class AssessmentContext(BaseModel):
    """Minimal source material selected for one assessment."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    assessment: str = Field(min_length=1)
    manuscript_id: str = Field(min_length=1)
    title: str = ""
    blocks: tuple[TextBlock, ...] = ()
    extraction_warnings: tuple[str, ...] = ()

    @property
    def block_ids(self) -> tuple[str, ...]:
        return tuple(block.block_id for block in self.blocks)

    @property
    def character_count(self) -> int:
        return sum(len(block.text) for block in self.blocks)


def build_methodology_context(
    manuscript: ManuscriptData,
) -> AssessmentContext:
    """Select methodology-relevant blocks without using the full-text field.

    Blocks are retained in their original document order. Only blocks assigned
    to an explicitly permitted section are included. Tables and captions are
    included only when their section is permitted as well.
    """
    selected = tuple(
        block.model_copy(deep=True)
        for block in manuscript.text_blocks
        if block.section in METHODOLOGY_SECTIONS
        and block.text.strip()
        and block.block_type != BlockType.UNKNOWN
    )

    return AssessmentContext(
        assessment="methodology",
        manuscript_id=manuscript.manuscript_id,
        title=manuscript.title,
        blocks=selected,
        extraction_warnings=tuple(manuscript.extraction_warnings),
    )
