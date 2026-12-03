"""Retired legacy step. Reviewer matching is outside the current MVP scope."""

from src.editorial_pipeline.pipeline import PipelineStep


class ReviewerRecommendationStep(PipelineStep):
    name = "reviewer_recommendation"

    def __init__(self, *args, **kwargs):
        raise RuntimeError("Legacy reviewer recommendation is disabled")

    def run(self, ctx):
        raise RuntimeError("Legacy reviewer recommendation is disabled")
