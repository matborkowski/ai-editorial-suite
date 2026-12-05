from types import SimpleNamespace

import pytest

from examples.generate_benchmark import CASES, build_manuscript
from src.editorial_pipeline import ui_adapter
from src.editorial_pipeline.screening_pipeline import ScreeningSummary
from src.editorial_pipeline.secure_pipeline import PipelineStatus


@pytest.fixture
def payload(tmp_path):
    path = tmp_path / "synthetic.docx"
    build_manuscript(CASES[3]).save(path)
    return path.read_bytes()


@pytest.mark.parametrize("confirmed", [False, None, 1, "true"])
def test_confirmation_required(monkeypatch, confirmed):
    def forbidden(*args, **kwargs):
        pytest.fail("Unconfirmed data reached authorization")

    monkeypatch.setattr(ui_adapter, "load_journal_config", forbidden)
    with pytest.raises(ui_adapter.DemoInputError):
        ui_adapter.screen_synthetic_upload(b"data", confirmed=confirmed)


@pytest.mark.parametrize("payload", [b"", "not bytes", b"12345"])
def test_invalid_input(monkeypatch, payload):
    monkeypatch.setattr(ui_adapter, "MAX_DOCX_FILE_BYTES", 4)
    with pytest.raises(ui_adapter.DemoInputError):
        ui_adapter.screen_synthetic_upload(payload, confirmed=True)


def test_summary_only_and_cleanup(monkeypatch, payload):
    original = ui_adapter.ScreeningPipeline.run
    paths = []

    def spy(self, path, request, config):
        paths.append(path)
        assert path.name == "manuscript.docx"
        assert path.read_bytes() == payload
        assert request.classification.value == "synthetic"
        assert request.mode.value == "demo"
        return original(self, path, request, config)

    monkeypatch.setattr(ui_adapter.ScreeningPipeline, "run", spy)
    summary = ui_adapter.screen_synthetic_upload(payload, confirmed=True)
    assert isinstance(summary, ScreeningSummary)
    assert summary.total_findings == 4
    assert summary.human_verification_required
    assert set(summary.model_dump()) == {
        "status",
        "total_findings",
        "human_verification_required",
        "assessment_statuses",
    }
    assert not paths[0].parent.exists()


@pytest.mark.parametrize("status", [PipelineStatus.FAILED, PipelineStatus.COMPLETED])
def test_failure_cleanup(monkeypatch, payload, status):
    paths = []

    def fail(self, path, request, config):
        paths.append(path)
        return SimpleNamespace(status=status, report=None)

    monkeypatch.setattr(ui_adapter.ScreeningPipeline, "run", fail)
    with pytest.raises(ui_adapter.DemoScreeningError):
        ui_adapter.screen_synthetic_upload(payload, confirmed=True)
    assert not paths[0].parent.exists()


def test_corrupt_document():
    with pytest.raises(ui_adapter.DemoScreeningError):
        ui_adapter.screen_synthetic_upload(b"not a DOCX", confirmed=True)
