import pytest
from unittest.mock import Mock

from src.editorial_pipeline.pipeline import PipelineRunner
from src.editorial_pipeline.steps.pre_desk_review import PreDeskReviewStep
from src.editorial_pipeline.steps.language_correction import LanguageCorrectionStep, correct_section


@pytest.mark.parametrize("step", [PreDeskReviewStep, LanguageCorrectionStep])
def test_legacy_external_step_disabled(step):
    with pytest.raises(RuntimeError, match="disabled"):
        step()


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
