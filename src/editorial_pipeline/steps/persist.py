"""Retired legacy step. Controlled report persistence is not implemented."""

from src.editorial_pipeline.pipeline import PipelineStep


class PersistStep(PipelineStep):
    name = "persist"

    def __init__(self, *args, **kwargs):
        raise RuntimeError("Legacy persistence is disabled")

    def run(self, ctx):
        raise RuntimeError("Legacy persistence is disabled")
