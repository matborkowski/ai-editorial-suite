"""Retired legacy step. Use ScreeningPipeline for authorized ingestion."""

from src.editorial_pipeline.pipeline import PipelineStep


class IngestionStep(PipelineStep):
    name = "ingestion"

    def __init__(self, *args, **kwargs):
        raise RuntimeError("Legacy ingestion is disabled")

    def run(self, ctx):
        raise RuntimeError("Legacy ingestion is disabled")
