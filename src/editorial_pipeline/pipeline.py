"""Legacy interfaces retained for compatibility; runner disabled."""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field


@dataclass
class PipelineContext:
    manuscript_path: str
    config: dict = field(default_factory=dict)
    data: dict = field(default_factory=dict)
    errors: list = field(default_factory=list)
    recommendation: str = ""


class PipelineStep(ABC):
    name: str = "unnamed_step"

    @abstractmethod
    def run(self, ctx: PipelineContext) -> PipelineContext: ...

    def should_run(self, ctx: PipelineContext) -> bool:
        return True


class PipelineRunner:
    def __init__(self, steps: list[PipelineStep]):
        self.steps = steps

    def run(self, manuscript_path: str, config: dict = None) -> PipelineContext:
        raise RuntimeError("Legacy pipeline disabled; use ScreeningPipeline")
