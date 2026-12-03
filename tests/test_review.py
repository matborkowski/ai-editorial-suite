from unittest.mock import Mock

import pytest

from src.editorial_pipeline.pipeline import PipelineContext, PipelineRunner
from src.editorial_pipeline.steps.ingestion import IngestionStep
from src.editorial_pipeline.steps.language_correction import (
    LanguageCorrectionStep,
    correct_section,
)
from src.editorial_pipeline.steps.persist import PersistStep
from src.editorial_pipeline.steps.pre_desk_review import PreDeskReviewStep
from src.editorial_pipeline.steps.reviewer_recommendation import (
    ReviewerRecommendationStep,
)

LEGACY_STEPS = [
    PreDeskReviewStep,
    LanguageCorrectionStep,
    IngestionStep,
    PersistStep,
    ReviewerRecommendationStep,
]


@pytest.mark.parametrize("step", LEGACY_STEPS)
def test_legacy_step_disabled(step):
    with pytest.raises(RuntimeError, match="disabled"):
        step()


@pytest.mark.parametrize("step", LEGACY_STEPS)
def test_direct_legacy_run_disabled(step):
    # Even an instance created without its constructor cannot execute a step.
    instance = object.__new__(step)
    ctx = PipelineContext(manuscript_path="synthetic.docx")
    with pytest.raises(RuntimeError, match="disabled"):
        instance.run(ctx)
    assert ctx.data == {}
    assert ctx.errors == []


def test_legacy_persist_does_not_create_directory(tmp_path):
    target = tmp_path / "outputs"
    with pytest.raises(RuntimeError, match="disabled"):
        PersistStep(output_dir=str(target))
    assert not target.exists()


def test_legacy_runner_does_not_execute_steps():
    step = Mock()
    with pytest.raises(RuntimeError, match="disabled"):
        PipelineRunner([step]).run("confidential.docx")
    step.run.assert_not_called()


def test_legacy_correction_helper_disabled():
    client = Mock()
    with pytest.raises(RuntimeError, match="disabled"):
        correct_section(client, "methods", "secret", "context")
    assert not client.mock_calls
