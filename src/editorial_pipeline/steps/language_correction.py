"""Retired language correction: outside current MVP scope."""

from src.editorial_pipeline.pipeline import PipelineStep


def correct_section(*args, **kwargs):
    raise RuntimeError("Legacy language correction is disabled")


class LanguageCorrectionStep(PipelineStep):
    name = "language_correction"

    def __init__(self, *args, **kwargs):
        raise RuntimeError("Legacy language correction is disabled")

    def run(self, ctx):
        raise RuntimeError("Legacy language correction is disabled")
