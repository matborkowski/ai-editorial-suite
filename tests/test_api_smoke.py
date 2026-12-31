import json
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from scientific_benchmark import api_smoke
from scientific_benchmark.benchmark_runner import load_cases, to_context
from src.editorial_pipeline.screening.llm_models import LLMAssessmentResponse
from src.editorial_pipeline.screening_models import AssessmentStatus
from tests.sdk_stub import install_raw_response


@pytest.fixture
def local(monkeypatch, tmp_path):
    monkeypatch.setattr(api_smoke.Path, "home", lambda: tmp_path)
    for name in ("CI", "GITHUB_ACTIONS", "OPENAI_LOG"):
        monkeypatch.delenv(name, raising=False)
    for name, value in {
        "AES_SMOKE_APPROVAL": api_smoke.APPROVAL,
        "AES_OPENAI_MODEL": "test-model",
        "OPENAI_API_KEY": "test-key-not-real",
        "AES_USD_TO_PLN": "5.50",
        "AES_INPUT_USD_PER_MILLION": "2",
        "AES_OUTPUT_USD_PER_MILLION": "10",
        "AES_CACHED_INPUT_USD_PER_MILLION": "0.10",
        "AES_CACHE_WRITE_USD_PER_MILLION": "2.50",
    }.items():
        monkeypatch.setenv(name, value)
    factory = MagicMock()
    client = factory.return_value.__enter__.return_value
    install_raw_response(client.responses)
    client.responses.parse.return_value = SimpleNamespace(
        status="completed",
        model="test-model-snapshot",
        id="resp_smoke_test",
        output_parsed=LLMAssessmentResponse(
            status=AssessmentStatus.NO_ISSUES_DETECTED,
            assessed_block_ids=("b001",),
        ),
        usage=SimpleNamespace(input_tokens=1000, output_tokens=500),
    )
    monkeypatch.setattr(api_smoke, "OpenAI", factory)
    return SimpleNamespace(
        factory=factory, client=client, root=tmp_path / ".aes-private"
    )


def test_fixed_context_matches_development_fixture():
    assert api_smoke.smoke_context() == to_context(load_cases("development")[0])


def test_default_cli_never_calls_provider(local, monkeypatch, capsys):
    monkeypatch.setattr("sys.argv", ["api_smoke"])
    assert api_smoke.main() == 0
    assert json.loads(capsys.readouterr().out)["api_calls"] == 0
    local.factory.assert_not_called()
    assert not local.root.exists()


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("CI", "true"),
        ("GITHUB_ACTIONS", "true"),
        ("OPENAI_LOG", "debug"),
        ("AES_SMOKE_APPROVAL", ""),
        ("AES_OPENAI_MODEL", ""),
        ("OPENAI_API_KEY", ""),
        ("AES_INPUT_USD_PER_MILLION", "0"),
        ("AES_USD_TO_PLN", "NaN"),
        ("AES_OUTPUT_USD_PER_MILLION", "1000000"),
    ],
)
def test_invalid_preflight_never_calls_provider(local, monkeypatch, name, value):
    monkeypatch.setenv(name, value)
    with pytest.raises(ValueError):
        api_smoke.execute_once()
    local.factory.assert_not_called()
    assert not (local.root / "smoke-attempt.json").exists()


def test_single_call_and_no_replay(local):
    result = api_smoke.execute_once()
    assert result["estimated_cost_pln"] == "0.041250"
    assert result["cached_tokens"] is None
    assert result["cache_write_tokens"] is None
    assert result["reasoning_tokens"] is None
    assert (local.root / "smoke-attempt.json").exists()
    assert (local.root / "smoke-result.json").exists()
    saved = json.loads((local.root / "smoke-result.json").read_text(encoding="utf-8"))
    assert saved["execution"]["response_id"] == "resp_smoke_test"
    assert saved["execution"]["resolved_model_id"] == "test-model-snapshot"
    assert "execution" not in result
    assert local.factory.call_args.kwargs["max_retries"] == 0
    assert local.factory.call_args.kwargs["base_url"] == "https://api.openai.com/v1"
    assert local.client.responses.parse.call_args.kwargs["store"] is False
    with pytest.raises(ValueError, match="already exists"):
        api_smoke.execute_once()
    local.client.responses.parse.assert_called_once()


def test_failed_attempt_cannot_be_retried(local, monkeypatch, capsys):
    local.client.responses.parse.side_effect = RuntimeError("secret marker")
    monkeypatch.setattr("sys.argv", ["api_smoke", "--execute"])
    assert api_smoke.main() == 1
    assert "secret marker" not in capsys.readouterr().out
    assert (local.root / "smoke-attempt.json").exists()
    assert not (local.root / "smoke-result.json").exists()
    assert api_smoke.main() == 1
    local.client.responses.parse.assert_called_once()


@pytest.mark.parametrize(
    "name",
    [
        "AES_CACHED_INPUT_USD_PER_MILLION",
        "AES_CACHE_WRITE_USD_PER_MILLION",
    ],
)
def test_missing_cache_price_denies_dispatch(local, monkeypatch, name):
    monkeypatch.delenv(name)

    with pytest.raises(ValueError):
        api_smoke.execute_once()

    local.factory.assert_not_called()
    assert not (local.root / "smoke-attempt.json").exists()


def test_smoke_reports_detailed_usage(local):
    local.client.responses.parse.return_value.usage = SimpleNamespace(
        input_tokens=2000,
        output_tokens=600,
        input_tokens_details=SimpleNamespace(
            cached_tokens=500,
            cache_write_tokens=1000,
        ),
        output_tokens_details=SimpleNamespace(
            reasoning_tokens=300,
        ),
    )

    result = api_smoke.execute_once()

    assert result["cached_tokens"] == 500
    assert result["cache_write_tokens"] == 1000
    assert result["reasoning_tokens"] == 300
    assert result["estimated_cost_pln"] == "0.052525"

    saved = json.loads((local.root / "smoke-result.json").read_text(encoding="utf-8"))

    settings = saved["experiment_settings"]["budget"]

    assert settings["cached_input_usd_per_million"] == "0.10"
    assert settings["cache_write_usd_per_million"] == "2.50"
    local.client.responses.parse.assert_called_once()


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("AES_INPUT_USD_PER_MILLION", "1.99"),
        ("AES_OUTPUT_USD_PER_MILLION", "9.99"),
        ("AES_CACHED_INPUT_USD_PER_MILLION", "0"),
        ("AES_CACHED_INPUT_USD_PER_MILLION", "0.09"),
        ("AES_CACHE_WRITE_USD_PER_MILLION", "0"),
        ("AES_CACHE_WRITE_USD_PER_MILLION", "2.49"),
        ("AES_USD_TO_PLN", "5.49"),
    ],
)
def test_underpriced_configuration_denies_dispatch(local, monkeypatch, name, value):
    monkeypatch.setenv(name, value)

    with pytest.raises(ValueError, match="reviewed minimum"):
        api_smoke.execute_once()

    local.factory.assert_not_called()
    assert not local.root.exists()


def test_private_directory_inside_other_git_tree_rejected(local, monkeypatch):
    (local.root.parent / ".git").mkdir()
    monkeypatch.setattr(
        api_smoke, "BudgetController", lambda *a: pytest.fail("Opened ledger")
    )
    with pytest.raises(ValueError, match="outside Git"):
        api_smoke.execute_once()
    assert not local.root.exists()
    local.factory.assert_not_called()


def test_pending_smoke_result_preserved_before_dispatch(local):
    local.root.mkdir()
    pending = local.root / "smoke-result.json.tmp"
    pending.write_bytes(b"previous")
    with pytest.raises(FileExistsError):
        api_smoke.execute_once()
    assert pending.read_bytes() == b"previous"
    assert not (local.root / "budget.sqlite3").exists()
    assert not (local.root / "smoke-attempt.json").exists()
    local.factory.assert_not_called()
