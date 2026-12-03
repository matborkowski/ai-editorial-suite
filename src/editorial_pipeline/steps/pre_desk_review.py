"""Retired external review step. Use ScreeningPipeline instead."""

from src.editorial_pipeline.pipeline import PipelineStep


class PreDeskReviewStep(PipelineStep):
    name = "pre_desk_review"

    def __init__(self, *args, **kwargs):
        raise RuntimeError("Legacy external review is disabled")

    def run(self, ctx):
        raise RuntimeError("Legacy external review is disabled")
