import json
from copy import deepcopy
from dataclasses import replace
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import httpx
import pytest
from openai import OpenAI

from scientific_benchmark import adjudication, benchmark_runner, evaluation, report
from scientific_benchmark.adjudication import finalize, prepare
from scientific_benchmark.benchmark_runner import load_cases, to_context
from scientific_benchmark.evaluation import evaluate
from src.editorial_pipeline.privacy_models import DataClassification, ProcessingRequest
from src.editorial_pipeline.screening.budget_controller import (
    BudgetConfig,
    BudgetController,
    BudgetError,
    TokenPrice,
)
from src.editorial_pipeline.screening.external_methodology import (
    ExternalMethodologyService,
)
from src.editorial_pipeline.screening.llm_models import LLMAssessmentResponse
from src.editorial_pipeline.screening.llm_provider_openai import OpenAIProvider
from src.editorial_pipeline.screening.provider_registry import (
    ProviderApproval,
    ProviderRegistry,
)
from src.editorial_pipeline.screening_models import AssessmentStatus, JournalConfig
from tests.sdk_stub import install_raw_response


def approved(service, **options):
    plan = {k: v for k, v in options.items() if k not in ("request", "max_calls")}
    plan.setdefault(
        "total_calls", len(load_cases(plan["split"])) * plan.get("repeats", 3)
    )
    return dict(
        options,
        total_calls=plan["total_calls"],
        approved_pin=benchmark_runner.preview(service, **plan)["pin"],
    )


def run(service, **options):
    return benchmark_runner.run(service, **approved(service, **options))


@pytest.fixture
def env(tmp_path, monkeypatch):
    freeze = benchmark_runner.freeze
    monkeypatch.setattr(freeze, "revision", lambda root: "a" * 40)
    manifest = tmp_path / "manifest.json"
    pin = freeze.create(freeze.ROOT, manifest, "fixture")
    client = Mock()
    install_raw_response(client.responses)
    client.responses.parse.return_value = SimpleNamespace(
        status="completed",
        model="test-model-snapshot",
        id="resp_benchmark_test",
        output_parsed=LLMAssessmentResponse(
            status=AssessmentStatus.NO_ISSUES_DETECTED,
            assessed_block_ids=("b001",),
        ),
        usage=SimpleNamespace(input_tokens=1000, output_tokens=500),
    )
    budget = BudgetController(
        tmp_path / "ledger.sqlite3",
        BudgetConfig(
            limit_pln=Decimal("100"),
            usd_to_pln=Decimal("4"),
            price=TokenPrice(Decimal("2"), Decimal("10")),
        ),
    )
    service = ExternalMethodologyService(
        provider=OpenAIProvider(model_id="test-model", client=client),
        registry=ProviderRegistry(
            approvals=(
                ProviderApproval(
                    provider_id="openai",
                    model_id="test-model",
                    allowed_classifications=(DataClassification.SYNTHETIC,),
                ),
            )
        ),
        budget=budget,
        input_token_bound=20000,
    )
    return SimpleNamespace(
        client=client,
        budget=budget,
        service=service,
        options=dict(
            request=ProcessingRequest(
                classification="synthetic",
                mode="api",
                processing_authorized=True,
                provider_approved=True,
            ),
            config=JournalConfig(journal_name="Synthetic", external_ai_allowed=True),
            split="development",
            checkpoint=tmp_path / "checkpoint.json",
            max_calls=1,
            manifest=manifest,
            manifest_pin=pin,
            max_pln=Decimal("100"),
        ),
    )


@pytest.mark.parametrize("split", ["development", "test"])
def test_fixtures(split):
    cases = load_cases(split)
    refs = json.loads(
        (benchmark_runner.ROOT / "ground_truth.json").read_text(encoding="utf-8")
    )
    retained = [r["case_id"] for r in refs if r["split"] == split]
    assert sorted(c["case_id"] for c in cases) == sorted(retained)
    template = json.loads(
        (benchmark_runner.ROOT / f"{split}_records_template.json").read_text(
            encoding="utf-8"
        )
    )
    assert sorted((r["case_id"], r["run"]) for r in template) == sorted(
        (key, i) for key in retained for i in range(1, 4)
    )
    for case in cases:
        assert to_context(case).blocks[0].text == case["blocks"][0]["text"]


def test_run_records_usage_without_adjudication(env):
    state = run(env.service, **env.options)
    record = state["records"][0]
    assert record["status"] == "completed"
    assert record["execution"]["resolved_model_id"] == "test-model-snapshot"
    assert record["execution"]["response_id"] == "resp_benchmark_test"
    assert record["adjudicated"] is False
    assert record["fabricated_data"] is None
    assert (
        Decimal(record["estimated_cost_pln"])
        == env.budget.committed_pln
        == Decimal("0.028000")
    )
    payload = str(env.client.responses.parse.call_args)
    assert "scientific_rationale" not in payload
    assert "expected_class" not in payload
    assert "expected_issue" not in payload
    assert "M001" not in payload


@pytest.mark.parametrize("assessment", ["issues_detected", "insufficient_information"])
@pytest.mark.parametrize("coverage", ["full", "partial"])
def test_v3_checkpoint_through_adjudication_and_evaluation(
    env, tmp_path, monkeypatch, assessment, coverage
):
    monkeypatch.setattr(benchmark_runner, "ROOT", tmp_path)
    block = {"block_id": "b001", "section": "methods", "text": "Samples were weighed."}
    blocks = [block]
    if coverage == "partial":
        blocks.append(dict(block, block_id="b002", text="Independent second block."))
    cases = [{"case_id": "demo", "blocks": blocks}]
    (tmp_path / "development_cases.json").write_text(
        json.dumps(cases), encoding="utf-8"
    )
    env.client.responses.parse.return_value.output_parsed = (
        LLMAssessmentResponse.model_validate_json(
            json.dumps(
                {
                    "status": assessment,
                    "assessed_block_ids": ["b001"],
                    "findings": [
                        {
                            "severity": "major",
                            "finding_kind": "missing_information",
                            "title": "Balance resolution",
                            "description": "Resolution is not reported.",
                            "recommended_action": "Specify the balance resolution.",
                        }
                    ],
                }
            )
        )
    )
    # These two isolated adapter fixtures use a single custom block.
    freeze = benchmark_runner.freeze
    monkeypatch.setattr(
        freeze,
        "verify",
        lambda *args: {
            "sha256": {
                "scientific_benchmark/development_cases.json": freeze.digest(
                    (tmp_path / "development_cases.json").read_bytes()
                )
            }
        },
    )
    run(env.service, **env.options, repeats=1)
    env.client.responses.parse.assert_called_once()
    path = env.options["checkpoint"]
    original = path.read_bytes()
    state = json.loads(original)
    assert state["identity"]["checkpoint_version"] == 3
    rows = prepare(state)
    finding = rows[0]["findings"][0]
    assert finding["source_finding"] == state["records"][0]["response"]["findings"][0]
    finding["outcome"] = "correct_detection"
    rows[0].update(adjudicated=True, fabricated_data=False)
    records = finalize(state, rows)
    assert records[0]["assessment_status"] == rows[0]["assessment_status"] == assessment
    truth = [
        {
            "case_id": "demo",
            "split": "development",
            "expected_class": "missing_information",
        }
    ]
    report = evaluate(truth, records, split="development", repeats=1)
    assert report["counts"]["correct_detection"] == report["planned_runs"] == 1
    assert report["source_coverage_counts"][coverage] == 1
    assert report["assessment_status_counts"] == {assessment: 1}
    assert report["counts"]["inconclusive_positive"] == 0
    assert state == json.loads(original)
    assert path.read_bytes() == original


def test_inconclusive_negative_from_runner_to_report(env, tmp_path, monkeypatch):
    monkeypatch.setattr(benchmark_runner, "ROOT", tmp_path)
    block = {"block_id": "b001", "section": "methods", "text": "Samples were weighed."}
    cases = [{"case_id": "control", "blocks": [block]}]
    (tmp_path / "development_cases.json").write_text(
        json.dumps(cases), encoding="utf-8"
    )
    env.client.responses.parse.return_value.output_parsed = LLMAssessmentResponse(
        status=AssessmentStatus.INSUFFICIENT_INFORMATION, assessed_block_ids=("b001",)
    )
    # These two isolated adapter fixtures use a single custom block.
    freeze = benchmark_runner.freeze
    monkeypatch.setattr(
        freeze,
        "verify",
        lambda *args: {
            "sha256": {
                "scientific_benchmark/development_cases.json": freeze.digest(
                    (tmp_path / "development_cases.json").read_bytes()
                )
            }
        },
    )
    run(env.service, **env.options, repeats=1)
    state = json.loads(env.options["checkpoint"].read_bytes())
    rows = prepare(state)
    rows[0].update(adjudicated=True, fabricated_data=False)
    records = finalize(state, rows)
    truth = [
        {"case_id": "control", "split": "development", "expected_class": "no_issue"}
    ]
    report = evaluate(truth, records, split="development", repeats=1)
    assert report["source_coverage_counts"]["full"] == 1
    assert report["evaluator_version"] == "0.5"
    assert report["counts"]["clean_negative"] == 0
    assert report["counts"]["inconclusive_negative"] == 1
    assert report["specificity_completed"] is None
    assert report["clean_negative_rate_all_planned"] == 0


@pytest.mark.parametrize(
    ("section", "key"),
    [
        ("identity", "experiment_settings"),
        ("identity", "journal_config_sha256"),
        ("identity", "prompt_version"),
        ("budget", "cached_input_usd_per_million"),
        ("record", "execution"),
        ("record", "cached_tokens"),
        ("record", "response"),
        ("record", "schema_valid"),
    ],
)
def test_v3_missing_metadata_rejected(env, section, key):
    state = run(env.service, **env.options)
    identity = state["identity"]
    sections = {
        "identity": identity,
        "budget": identity["experiment_settings"]["budget"],
        "record": state["records"][0],
    }
    del sections[section][key]
    with pytest.raises(ValueError):
        prepare(state)


@pytest.mark.parametrize(
    "change",
    [
        {"cached_tokens": 1001},
        {"execution": {}},
        {"estimated_cost_pln": "NaN"},
        {"source_locations_valid": False},
        {"response": {"status": "invalid"}},
    ],
)
def test_malformed_v3_completion_rejected(env, change):
    state = run(env.service, **env.options)
    state["records"][0].update(change)
    with pytest.raises(ValueError):
        prepare(state)


def test_historical_checkpoint_versions_are_not_interchangeable(env):
    state = run(env.service, **env.options)
    identity = state["identity"]
    settings = identity["experiment_settings"]
    # Early v3 checkpoints predate explicit prompt cache options.
    del settings["provider"]["prompt_cache_options"]
    expected = prepare(state)
    identity["checkpoint_version"] = 2
    with pytest.raises(ValueError, match="Incompatible v2 checkpoint settings"):
        prepare(state)
    for key in ("cached_input_usd_per_million", "cache_write_usd_per_million"):
        del settings["budget"][key]
    with pytest.raises(ValueError, match="Incompatible v2 checkpoint usage"):
        prepare(state)
    for key in ("cached_tokens", "cache_write_tokens", "reasoning_tokens"):
        del state["records"][0][key]
    historical = prepare(state)
    for old, current in zip(historical, expected, strict=True):
        assert old.pop("provenance") != current.pop("provenance")
        assert old == current


@pytest.fixture(params=[2, 3])
def review_checkpoint(env, request):
    state = run(env.service, **dict(env.options, max_calls=2))
    if request.param == 2:
        identity = state["identity"]
        identity["checkpoint_version"] = 2
        settings = identity["experiment_settings"]
        del settings["provider"]["prompt_cache_options"]
        for key in ("cached_input_usd_per_million", "cache_write_usd_per_million"):
            del settings["budget"][key]
        for record in state["records"]:
            for key in ("cached_tokens", "cache_write_tokens", "reasoning_tokens"):
                del record[key]
    return state


@pytest.mark.parametrize("second", ["other-model", None])
def test_review_rejects_mixed_models(review_checkpoint, second):
    review_checkpoint["records"][1]["execution"]["resolved_model_id"] = second
    with pytest.raises(ValueError, match="Provider-reported model changed"):
        prepare(review_checkpoint)


def test_review_accepts_consistently_unknown_model(review_checkpoint):
    for record in review_checkpoint["records"]:
        record["execution"]["resolved_model_id"] = None
    identity = review_checkpoint["identity"]
    assert (
        len(prepare(review_checkpoint))
        == len(load_cases(identity["split"])) * identity["repeats"]
    )
    del review_checkpoint["records"][0]["execution"]["resolved_model_id"]
    with pytest.raises(ValueError):
        prepare(review_checkpoint)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("reasoning_effort", "high"),
        ("max_output_tokens", 128),
        ("service_tier", "flex"),
        ("store", True),
    ],
)
def test_review_rejects_settings_mismatch(review_checkpoint, field, value):
    review_checkpoint["identity"]["experiment_settings"]["provider"][field] = value
    before = json.dumps(review_checkpoint)
    with pytest.raises(ValueError):
        prepare(review_checkpoint)
    assert json.dumps(review_checkpoint) == before


@pytest.mark.parametrize("field", ["requested_service_tier", "store"])
def test_review_does_not_infer_execution_defaults(review_checkpoint, field):
    del review_checkpoint["records"][0]["execution"][field]
    with pytest.raises(ValueError, match="Inconsistent checkpoint execution"):
        prepare(review_checkpoint)


def test_review_compares_requested_tier_only(review_checkpoint):
    review_checkpoint["records"][0]["execution"]["reported_service_tier"] = "other"
    assert prepare(review_checkpoint)[0]["status"] == "completed"


@pytest.mark.parametrize(
    ("group", "field", "value"),
    [
        (None, "input_token_bound", True),
        (None, "input_token_bound", 0),
        ("provider", "provider_id", "unknown"),
        ("provider", "reasoning_effort", "invalid"),
        ("provider", "max_output_tokens", 0),
        ("provider", "store", 0),
        ("provider", "prompt_cache_options", {"mode": "implicit"}),
        ("budget", "limit_pln", "NaN"),
        ("budget", "usd_to_pln", "0"),
        ("budget", "input_usd_per_million", -1),
        ("budget", "output_usd_per_million", "-1"),
        ("budget", "cached_input_usd_per_million", "1"),
        ("budget", "cache_write_usd_per_million", "Infinity"),
        ("budget", "reserve_output_tokens", True),
    ],
)
def test_review_rejects_invalid_settings_without_completions(env, group, field, value):
    state = run(env.service, **env.options)
    state["records"] = [
        {"case_id": state["records"][0]["case_id"], "run": 1, "status": "in_flight"}
    ]
    assert prepare(state)[0]["status"] == "needs_review"
    settings = state["identity"]["experiment_settings"]
    target = settings[group] if group else settings
    target[field] = value
    with pytest.raises(ValueError):
        prepare(state)


def test_resume_does_not_repeat_completed_run(env):
    first = run(env.service, **env.options)
    second = run(env.service, **env.options)
    assert len(second["records"]) == 2
    assert first["records"][0] == second["records"][0]
    assert second["records"][1]["run"] == 2
    assert env.client.responses.parse.call_count == 2


def test_failure_halts_and_blocks_resume(env):
    env.client.responses.parse.side_effect = RuntimeError("secret marker")
    state = run(env.service, **env.options)
    assert state["records"][0]["status"] == "unresolved"
    assert "secret marker" not in str(state)
    with pytest.raises(ValueError, match="Unresolved"):
        run(env.service, **env.options)
    assert env.client.responses.parse.call_count == 1


def test_split_change_rejected(env):
    run(env.service, **env.options)
    with pytest.raises(ValueError, match="identity"):
        run(env.service, **dict(env.options, split="test"))
    assert env.client.responses.parse.call_count == 1


def test_permission_required(env):
    request = env.options["request"].model_copy(update={"provider_approved": False})
    with pytest.raises(ValueError, match="authorization"):
        run(env.service, **dict(env.options, request=request))
    env.client.responses.parse.assert_not_called()


def test_no_implicit_call_limit(env):
    with pytest.raises(ValueError, match="max_calls"):
        run(env.service, **dict(env.options, max_calls=0))
    env.client.responses.parse.assert_not_called()


@pytest.mark.parametrize(
    ("target", "field", "value"),
    [
        ("provider", "_reasoning_effort", "high"),
        ("provider", "_max_output_tokens", 2048),
        ("service", "_input_token_bound", 21000),
        ("budget", "usd_to_pln", Decimal("5.50")),
        ("budget", "limit_pln", Decimal("90")),
        ("price", "output_usd_per_million", Decimal("12")),
        ("price", "input_usd_per_million", Decimal("3")),
        ("budget", "reserve_output_tokens", 2048),
        ("ledger", "database_path", "other.sqlite3"),
    ],
)
def test_changed_experiment_settings_block_resume(env, target, field, value):
    opts = approved(env.service, **env.options)
    benchmark_runner.run(env.service, **opts)
    if target == "provider":
        setattr(env.service._provider, field, value)
    elif target == "service":
        setattr(env.service, field, value)
    elif target == "budget":
        env.budget.config = replace(env.budget.config, **{field: value})
    elif target == "price":
        price = replace(env.budget.config.price, **{field: value})
        env.budget.config = replace(env.budget.config, price=price)
    else:
        setattr(env.budget, field, value)
    with pytest.raises(ValueError, match="identity"):
        benchmark_runner.run(env.service, **opts)
    assert env.client.responses.parse.call_count == 1


def test_legacy_checkpoint_cannot_resume(env):
    state = run(env.service, **env.options)
    del state["identity"]["checkpoint_version"]
    del state["identity"]["experiment_settings"]
    env.options["checkpoint"].write_text(json.dumps(state), encoding="utf-8")
    with pytest.raises(ValueError, match="identity"):
        run(env.service, **env.options)
    assert env.client.responses.parse.call_count == 1


def test_reported_model_drift_stops_and_prevents_resume(env):
    run(env.service, **env.options)
    env.client.responses.parse.return_value.model = "different-snapshot"
    state = run(env.service, **dict(env.options, max_calls=5))
    assert len(state["records"]) == 2
    assert env.client.responses.parse.call_count == 2
    with pytest.raises(ValueError, match="model changed"):
        run(env.service, **env.options)
    assert env.client.responses.parse.call_count == 2


def test_batch_size_can_change_without_invalidating_identity(env):
    run(env.service, **env.options)
    state = run(env.service, **dict(env.options, max_calls=2))
    assert len(state["records"]) == 3
    assert env.client.responses.parse.call_count == 3


def test_settings_changed_during_run_prevents_next_dispatch(env):
    response = env.client.responses.parse.return_value

    def change_settings(**kwargs):
        env.service._provider._reasoning_effort = "high"
        return response

    env.client.responses.parse.side_effect = change_settings
    state = run(env.service, **dict(env.options, max_calls=3))
    assert state["records"][-1]["status"] == "unresolved"
    assert env.client.responses.parse.call_count == 1


def test_checkpoint_records_detailed_usage(env):
    env.budget.config = replace(
        env.budget.config,
        price=TokenPrice(
            Decimal("2"),
            Decimal("10"),
            Decimal("0.10"),
            Decimal("2.50"),
        ),
    )

    env.client.responses.parse.return_value.usage = SimpleNamespace(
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

    state = run(env.service, **env.options)
    record = state["records"][0]

    assert state["identity"]["checkpoint_version"] == 3
    assert record["cached_tokens"] == 500
    assert record["cache_write_tokens"] == 1000
    assert record["reasoning_tokens"] == 300
    assert record["estimated_cost_pln"] == "0.038200"
    assert prepare(state)[0]["status"] == "completed"


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("cached_input_usd_per_million", Decimal("0.20")),
        ("cache_write_usd_per_million", Decimal("5.00")),
    ],
)
def test_cache_price_change_blocks_resume(env, field, value):
    env.budget.config = replace(
        env.budget.config,
        price=TokenPrice(
            Decimal("2"),
            Decimal("10"),
            Decimal("0.10"),
            Decimal("2.50"),
        ),
    )

    run(env.service, **env.options)

    env.budget.config = replace(
        env.budget.config,
        price=replace(
            env.budget.config.price,
            **{field: value},
        ),
    )

    with pytest.raises(ValueError, match="identity"):
        run(env.service, **env.options)

    assert env.client.responses.parse.call_count == 1


def test_guard_cumulative_limit_and_rollback(env):
    opts = approved(env.service, **env.options, total_calls=2)
    path = opts["checkpoint"]
    benchmark_runner.run(env.service, **opts)
    old = path.read_bytes()
    for _ in range(2):
        benchmark_runner.run(env.service, **dict(opts, max_calls=5))
    assert env.client.responses.parse.call_count == 2
    path.write_bytes(old)
    with pytest.raises(ValueError, match="rollback"):
        benchmark_runner.run(env.service, **opts)
    assert env.client.responses.parse.call_count == 2


def test_guard_rejects_changed_plan_and_manifest(env):
    opts = approved(env.service, **env.options, total_calls=2)
    for change in (
        dict(total_calls=3),
        dict(max_pln=Decimal("50")),
        dict(repeats=1),
        dict(checkpoint=opts["checkpoint"].with_name("other")),
    ):
        with pytest.raises(ValueError, match="identity"):
            benchmark_runner.run(env.service, **dict(opts, **change))
    opts["manifest"].write_bytes(b"changed")
    with pytest.raises(ValueError, match="SHA-256"):
        benchmark_runner.run(env.service, **opts)
    env.client.responses.parse.assert_not_called()


def test_guard_insufficient_funds(env):
    for changes in (
        dict(max_pln=Decimal("0.001")),
        dict(max_pln=Decimal("NaN")),
        dict(total_calls=True),
        dict(total_calls=61),
    ):
        with pytest.raises(ValueError):
            run(env.service, **dict(env.options, **changes))
    env.budget.config = replace(env.budget.config, limit_pln=Decimal("1"))
    with pytest.raises(ValueError, match="budget"):
        run(env.service, **env.options)
    env.client.responses.parse.assert_not_called()


def test_guard_rechecks_case_bytes(env):
    with pytest.raises(ValueError, match="bytes"):
        load_cases("development", expected_hash="0" * 64)


def preview_options(env):
    return {
        k: v for k, v in env.options.items() if k not in ("request", "max_calls")
    } | {"total_calls": 2}


@pytest.mark.parametrize("repeats", [False, True, 0, -1, 1.5, "3"])
def test_bad_repeat_count_rejected_before_preview(env, repeats):
    with pytest.raises(ValueError, match="repeats"):
        benchmark_runner.preview(env.service, **preview_options(env), repeats=repeats)


@pytest.mark.parametrize(
    "restore", ["fresh", "old_snapshot", "paired_rollback", "missing_files", "complete"]
)
def test_ledger_and_checkpoint_must_agree_on_resume(env, restore):
    opts = approved(env.service, **env.options, total_calls=3)
    path = Path(env.budget.database_path)
    initial = path.read_bytes()
    checkpoint = opts["checkpoint"]
    guard = checkpoint.with_suffix(".json.guard")
    benchmark_runner.run(env.service, **opts)
    first = checkpoint.read_bytes(), guard.read_bytes()
    benchmark_runner.run(env.service, **opts)
    if restore == "fresh":
        path.rename(path.with_suffix(".backup"))
        env.service._budget = BudgetController(path, env.budget.config)
        preview = benchmark_runner.preview(
            env.service, **(preview_options(env) | {"total_calls": 3})
        )
        assert preview["budget_ready"] is False
        assert preview["pending_calls"] is None
        with pytest.raises(ValueError, match="identity"):
            benchmark_runner.run(env.service, **opts)
    else:
        if restore == "old_snapshot":
            path.write_bytes(initial)
        elif restore == "paired_rollback":
            checkpoint.write_bytes(first[0])
            guard.write_bytes(first[1])
        elif restore == "missing_files":
            checkpoint.unlink()
            guard.unlink()
        env.service._budget = BudgetController.open_existing(path, env.budget.config)
        assert env.service._budget.ledger_id == env.budget.ledger_id
        if restore == "complete":
            state = benchmark_runner.run(env.service, **opts)
            assert state["run_status"] == "completed"
            assert len({r["reservation_id"] for r in state["records"]}) == 3
            assert env.client.responses.parse.call_count == 3
            return
        with pytest.raises(BudgetError, match="history"):
            benchmark_runner.run(env.service, **opts)
    assert env.client.responses.parse.call_count == 2


def test_preview_separates_positive_balance_and_dispatch_block(env):
    reservation = env.budget.reserve(input_tokens=5)
    env.budget.mark_uncertain(reservation)
    preview = benchmark_runner.preview(env.service, **preview_options(env))
    assert Decimal(preview["remaining_pln"]) > Decimal(preview["maximum_pln"])
    assert preview["budget_ready"] is False
    assert preview["requires_reconciliation"] is True
    with pytest.raises(ValueError, match="reconciliation"):
        run(env.service, **env.options)
    env.client.responses.parse.assert_not_called()


def test_old_sdk_signature_stops_before_reservation_and_is_not_scored(env):
    def incompatible(*, model):
        pytest.fail("No call permitted")

    env.client.responses.parse = incompatible
    state = run(env.service, **env.options)
    assert state["stop_reason"] == "client_preflight"
    assert state["records"][0]["phase"] == "not_sent"
    assert state["records"][0]["reservation_id"] is None
    assert env.budget.availability() == (Decimal("100"), False)
    rows = prepare(state)
    assert finalize(state, rows)[0]["status"] == "not_run"
    rows[0].update(status="provider_error", adjudicated=True)
    with pytest.raises(ValueError, match="Unexecuted"):
        finalize(state, rows)
    with pytest.raises(ValueError, match="Unresolved"):
        run(env.service, **env.options)


def test_guarded_error_and_read_only_crash_diagnosis(env, monkeypatch, capsys):
    env.client.responses.parse.side_effect = TimeoutError("private message")
    state = run(env.service, **env.options)
    checkpoint = env.options["checkpoint"]
    assert adjudication.read_checkpoint(checkpoint) == state
    assert state["records"][0]["phase"] == "dispatch_unknown"
    assert state["records"][0]["estimated_cost_pln"] is None
    assert env.budget.availability()[1] is True
    checkpoint.write_bytes(checkpoint.read_bytes() + b" ")
    with pytest.raises(ValueError, match="guard"):
        adjudication.read_checkpoint(checkpoint)
    monkeypatch.setattr("sys.argv", ["adjudication", str(checkpoint), "--diagnose"])
    adjudication.main()
    assert json.loads(capsys.readouterr().out) == {
        "unverified": True,
        "records": 1,
        "unresolved": 1,
    }
    env.client.responses.parse.assert_called_once()


def test_last_call_model_change_takes_precedence_over_limit(env):
    opts = approved(env.service, **env.options, total_calls=2)
    assert benchmark_runner.run(env.service, **opts)["run_status"] == "paused"
    env.client.responses.parse.return_value.model = "different"
    state = benchmark_runner.run(env.service, **opts)
    assert state["run_status"] == "stopped"
    assert state["stop_reason"] == "model_changed"
    assert adjudication.read_checkpoint(opts["checkpoint"]) == state
    with pytest.raises(ValueError, match="model changed"):
        prepare(state)


def test_review_without_findings_binds_complete_checkpoint(env):
    state = run(env.service, **env.options)
    rows = prepare(state)
    rows[0].update(adjudicated=True, fabricated_data=False)
    assert rows[0]["findings"] == []
    changed = deepcopy(state)
    changed["records"][0]["response"]["summary"] = "Different answer."
    with pytest.raises(ValueError, match="provenance"):
        finalize(changed, rows)
    other = run(
        env.service,
        **dict(
            env.options, checkpoint=env.options["checkpoint"].with_name("other.json")
        ),
    )
    with pytest.raises(ValueError, match="provenance"):
        finalize(other, rows)


@pytest.mark.parametrize("cause", ["output_guard", "invalid_schema"])
def test_rejection_before_location_check_is_unknown(env, monkeypatch, cause):
    if cause == "output_guard":

        def reject(*args):
            raise ValueError("private error")

        monkeypatch.setattr(
            "src.editorial_pipeline.screening.external_methodology.LLMOutputGuard.validate",
            reject,
        )
    else:
        env.client.responses.parse.return_value.output_parsed = {
            "status": "private error"
        }
    state = run(env.service, **env.options)
    row = prepare(state)[0]
    assert state["stop_reason"] == cause
    assert row["schema_valid"] is (cause != "invalid_schema")
    assert row["source_locations_valid"] is None
    assert row["status"] == "invalid_output"
    assert "private error" not in str(state)
    assert (
        Decimal(state["records"][0]["estimated_cost_pln"]) == env.budget.committed_pln
    )


@pytest.fixture
def isolated_plan(env, tmp_path, monkeypatch):
    """Use only fabricated references when testing end-to-end scoring."""
    freeze = benchmark_runner.freeze
    root = tmp_path / "synthetic"
    folder = root / "scientific_benchmark"
    folder.mkdir(parents=True)
    (root / "docs").mkdir()
    (root / "docs/SCIENTIFIC_BENCHMARK_VALIDATION_PROTOCOL.md").write_bytes(
        b"# Protocol v1"
    )
    (folder / "evaluation.py").write_bytes(b"# evaluator")
    refs = []
    for split in freeze.SPLITS:
        block = dict(block_id="b001", section="methods", text="Demo.")
        cases = [dict(case_id=split, blocks=[block])]
        (folder / f"{split}_cases.json").write_bytes(json.dumps(cases).encode())
        refs.append(dict(case_id=split, split=split, expected_class="observed_issue"))
    env.truth = folder / "ground_truth.json"
    env.truth.write_bytes(json.dumps(refs).encode())
    monkeypatch.setattr(benchmark_runner, "ROOT", folder)
    monkeypatch.setattr(freeze, "ROOT", root)
    manifest = tmp_path / "isolated.json"
    pin = freeze.create(root, manifest, "offline")
    env.options = approved(
        env.service, **dict(env.options, manifest=manifest, manifest_pin=pin, repeats=2)
    )
    return env


def test_rejected_source_through_scoring_and_markdown(
    isolated_plan, tmp_path, monkeypatch
):
    env = isolated_plan
    opts = env.options
    benchmark_runner.run(env.service, **opts)
    env.client.responses.parse.return_value.output_parsed = LLMAssessmentResponse(
        status=AssessmentStatus.NO_ISSUES_DETECTED,
        assessed_block_ids=("foreign",),
        summary="rejected private output",
    )
    state = benchmark_runner.run(env.service, **opts)
    assert state == adjudication.read_checkpoint(opts["checkpoint"])
    bad = state["records"][-1]
    assert bad["failure"] == "invalid_source"
    assert bad["reservation_id"]
    assert bad["phase"] == "response_received"
    assert "rejected private output" not in str(state)
    assert (
        sum(Decimal(r["estimated_cost_pln"]) for r in state["records"])
        == env.budget.committed_pln
    )
    draft = prepare(state)
    assert draft[1]["status"] == "invalid_output"
    assert draft[1]["assessment_status"] == "no_issues_detected"
    draft[0].update(adjudicated=True, fabricated_data=False)
    draft[1].update(adjudicated=True)
    records = finalize(state, draft)
    draft[1]["source_locations_valid"] = None
    with pytest.raises(ValueError, match="evidence"):
        finalize(state, draft)
    output = tmp_path / "out.json"
    final = tmp_path / "scored.json"
    final.write_bytes(json.dumps(records).encode())
    args = [
        "evaluation",
        "--records",
        str(final),
        "--truth",
        str(env.truth),
        "--split",
        "development",
        "--repeats",
        "2",
        "--output",
        str(output),
    ]
    monkeypatch.setattr("sys.argv", args)
    with pytest.raises(ValueError, match="require checkpoint"):
        evaluation.main()
    args.extend(
        [
            "--checkpoint",
            str(opts["checkpoint"]),
            "--approved-pin",
            opts["approved_pin"],
            "--manifest",
            str(opts["manifest"]),
            "--manifest-pin",
            opts["manifest_pin"],
            "--bootstrap",
        ]
    )
    evaluation.main()
    result = json.loads(output.read_bytes())
    assert result["inputs_verified"] is True
    assert result["provenance"] == records[0]["provenance"]
    assert result["technical"]["source_locations_valid"] == {
        "true": 1,
        "assessed": 2,
        "rate": 0.5,
    }
    assert result["target_detection_end_to_end"]["fn"] == 2
    assert result["counts"]["invalid_output"] == 1
    text = report.render(result)
    assert "technical · source locations valid · rate | 50.00%" in text
    assert "| source locations valid | 1 | 2 | 0 |" in text
    assert "| fabricated data | 0 | 1 | 1 |" in text
    assert opts["approved_pin"] in text and opts["manifest_pin"] in text
    assert "rejected private output" not in text


def test_bound_scoring_denies_swapped_inputs_before_metrics(
    isolated_plan, tmp_path, monkeypatch
):
    env = isolated_plan
    opts = env.options
    state = benchmark_runner.run(env.service, **opts)
    draft = prepare(state)
    draft[0].update(adjudicated=True, fabricated_data=False)
    records = finalize(state, draft)
    path = tmp_path / "records.json"
    path.write_bytes(json.dumps(records).encode())
    truth = tmp_path / "other.json"
    truth.write_bytes(env.truth.read_bytes() + b" ")
    args = [
        "evaluation",
        "--truth",
        str(truth),
        "--records",
        str(path),
        "--split",
        "development",
        "--repeats",
        "2",
        "--checkpoint",
        str(opts["checkpoint"]),
        "--approved-pin",
        opts["approved_pin"],
        "--manifest",
        str(opts["manifest"]),
        "--manifest-pin",
        opts["manifest_pin"],
    ]
    monkeypatch.setattr("sys.argv", args)
    monkeypatch.setattr(
        evaluation, "evaluate", lambda *a: pytest.fail("Scoring must not start")
    )
    with pytest.raises(ValueError, match="reference bytes"):
        evaluation.main()
    truth.write_bytes(env.truth.read_bytes())
    records[0]["source_locations_valid"] = False
    path.write_bytes(json.dumps(records).encode())
    with pytest.raises(ValueError, match="guarded checkpoint"):
        evaluation.main()
    args[args.index("--approved-pin") + 1] = "a" * 64
    with pytest.raises(ValueError, match="Unapproved"):
        evaluation.main()
    records[0].pop("provenance")
    path.write_bytes(json.dumps(records).encode())
    with pytest.raises(ValueError, match="Mixed"):
        evaluation.main()


def test_settled_overrun_is_preserved_and_stops(env):
    env.client.responses.parse.return_value.usage.input_tokens = 500_000
    state = run(env.service, **env.options)
    row = state["records"][0]
    assert state["stop_reason"] == "reconciliation_required"
    assert row["phase"] == "response_received"
    assert Decimal(row["estimated_cost_pln"]) == env.budget.committed_pln > 0
    assert row["schema_valid"] is True
    assert row["source_locations_valid"] is None
    assert env.budget.availability()[1] is True


def test_preview_only_requires_funds_for_outstanding_calls(env):
    env.budget.config = replace(env.budget.config, limit_pln=Decimal("0.66"))
    plan = preview_options(env)
    first = benchmark_runner.preview(env.service, **plan)
    assert first["budget_ready"] is True
    opts = approved(env.service, **env.options, total_calls=2)
    benchmark_runner.run(env.service, **opts)
    second = benchmark_runner.preview(env.service, **plan)
    assert Decimal(second["remaining_pln"]) < Decimal(second["maximum_pln"])
    assert second["pending_calls"] == 1
    assert second["budget_ready"] is True
    benchmark_runner.run(env.service, **opts)
    assert benchmark_runner.preview(env.service, **plan)["pending_calls"] == 0


@pytest.mark.parametrize(
    "event",
    [
        "ambient",
        "redirects",
        "http_307",
        "timeout",
        "success",
        "400",
        "404",
        "401",
        "403",
        "429",
        "500",
        "connection",
    ],
)
def test_cr44_through_http_transport(isolated_plan, event):
    """Exercise the real SDK and ledger with a local, non-network HTTP transport."""
    env = isolated_plan
    requests = []

    def respond(request):
        requests.append(request)
        if event.isdigit():
            return httpx.Response(
                int(event), json={"error": {"message": "private payload"}}
            )
        if event == "connection":
            raise httpx.ConnectError("private payload", request=request)
        if event == "http_307":
            return httpx.Response(
                307, headers={"Location": "https://example.invalid/retry"}
            )
        if event == "timeout":
            raise httpx.ReadTimeout("simulated", request=request)
        return httpx.Response(
            200,
            json={
                "id": "resp_mock",
                "object": "response",
                "model": "offline",
                "status": "completed",
                "output": [
                    {
                        "id": "msg_mock",
                        "type": "message",
                        "role": "assistant",
                        "status": "completed",
                        "content": [
                            {
                                "type": "output_text",
                                "annotations": [],
                                "text": env.client.responses.parse.return_value.output_parsed.model_dump_json(),
                            }
                        ],
                    }
                ],
                "usage": {
                    "input_tokens": 1000,
                    "output_tokens": 500,
                    "total_tokens": 1500,
                },
            },
        )

    with httpx.Client(
        transport=httpx.MockTransport(respond),
        timeout=120.0,
        trust_env=event == "ambient",
        follow_redirects=event == "redirects",
    ) as transport:
        with OpenAI(
            api_key="offline-test",
            base_url="https://api.openai.com/v1",
            max_retries=0,
            timeout=120.0,
            http_client=transport,
        ) as sdk:
            env.service._provider = OpenAIProvider(model_id="test-model", client=sdk)
            state = benchmark_runner.run(env.service, **env.options)
            row = state["records"][0]
            assert adjudication.read_checkpoint(env.options["checkpoint"]) == state
            if event in ("ambient", "redirects"):
                assert not requests
                assert row["phase"] == "not_sent"
                assert row["failure"] == "client_preflight"
                assert row["reservation_id"] is None
                assert env.budget.committed_pln == 0
                return
            assert len(requests) == 1
            payload = json.loads(requests[0].content)
            assert payload["store"] is False
            assert "expected_class" not in str(payload)
            if event == "success":
                assert row["status"] == "completed"
                assert state["run_status"] == "paused"
                assert env.budget.committed_pln == Decimal("0.028000")
                env.service._budget = BudgetController.open_existing(
                    env.budget.database_path, env.budget.config
                )
                final = benchmark_runner.run(env.service, **env.options)
                assert final["run_status"] == "completed"
                assert len(requests) == 2
                assert env.budget.committed_pln == Decimal("0.056000")
                return
            assert row["phase"] == "dispatch_unknown"
            assert row["failure"] == {
                "400": "invalid_request",
                "404": "resource_unavailable",
                "401": "authentication_error",
                "403": "permission_denied",
                "429": "rate_or_quota_limit",
                "500": "provider_server_error",
                "timeout": "provider_timeout",
                "connection": "connection_error",
            }.get(event, "provider_error")
            assert "private payload" not in json.dumps(state)
            assert row["estimated_cost_pln"] is None
            assert env.budget.availability()[1] is True
            with pytest.raises(ValueError, match="Unresolved"):
                benchmark_runner.run(env.service, **env.options)
            assert len(requests) == 1


@pytest.mark.parametrize("completed_before_failure", [0, 1])
def test_cr44_interruption_between_checkpoint_and_guard(
    isolated_plan, monkeypatch, capsys, completed_before_failure
):
    env = isolated_plan
    checkpoint = env.options["checkpoint"]
    guard = checkpoint.with_suffix(".json.guard")
    if completed_before_failure:
        benchmark_runner.run(env.service, **env.options)
    previous = guard.read_bytes() if guard.exists() else None
    original = benchmark_runner.os.replace

    def fail_guard(src, dest):
        if dest == guard:
            raise OSError("simulated guard write failure")
        return original(src, dest)

    with monkeypatch.context() as m:
        m.setattr(benchmark_runner.os, "replace", fail_guard)
        with pytest.raises(OSError, match="guard write failure"):
            benchmark_runner.run(env.service, **env.options)
    count = completed_before_failure + 1
    assert env.client.responses.parse.call_count == count
    assert env.budget.committed_pln == count * Decimal("0.028000")
    assert env.budget.availability()[1] is False
    assert (guard.read_bytes() if guard.exists() else None) == previous
    assert guard.with_suffix(".guard.tmp").exists()
    saved = checkpoint.read_bytes()
    with pytest.raises(ValueError, match="guard"):
        adjudication.read_checkpoint(checkpoint)
    with pytest.raises(ValueError, match="guard"):
        benchmark_runner.run(env.service, **env.options)
    monkeypatch.setattr("sys.argv", ["adjudication", str(checkpoint), "--diagnose"])
    adjudication.main()
    assert json.loads(capsys.readouterr().out) == {
        "unverified": True,
        "records": count,
        "unresolved": 0,
    }
    assert checkpoint.read_bytes() == saved
    assert env.client.responses.parse.call_count == count


def test_cr44_pending_lock_not_removed(isolated_plan):
    env = isolated_plan
    lock = env.options["checkpoint"].with_suffix(".json.lock")
    lock.touch()
    with pytest.raises(FileExistsError):
        benchmark_runner.run(env.service, **env.options)
    assert lock.exists()
    assert env.budget.committed_pln == 0
    env.client.responses.parse.assert_not_called()


def test_cr44_interrupt_after_dispatch_before_response(isolated_plan):
    env = isolated_plan
    env.client.responses.parse.side_effect = KeyboardInterrupt
    with pytest.raises(KeyboardInterrupt):
        benchmark_runner.run(env.service, **env.options)
    checkpoint = env.options["checkpoint"]
    record = json.loads(checkpoint.read_bytes())["records"][0]
    assert record["status"] == "in_flight"
    assert not checkpoint.with_suffix(".json.guard").exists()
    budget = BudgetController.open_existing(env.budget.database_path, env.budget.config)
    env.service._budget = budget
    assert budget.availability()[1] is True
    assert budget.committed_pln == budget.estimate_pln(20000, 4096)
    with pytest.raises(ValueError, match="Unresolved"):
        benchmark_runner.run(env.service, **env.options)
    env.client.responses.parse.assert_called_once()


def test_expected_completed_calls_prevents_replay_under_lock(env):
    options = approved(env.service, **env.options)
    benchmark_runner.run(env.service, **options, expected_completed_calls=0)
    assert env.client.responses.parse.call_count == 1
    with pytest.raises(ValueError, match="Approved batch progress changed"):
        benchmark_runner.run(env.service, **options, expected_completed_calls=0)
    assert env.client.responses.parse.call_count == 1
    assert not Path(str(options["checkpoint"]) + ".lock").exists()
    benchmark_runner.run(env.service, **options, expected_completed_calls=1)
    assert env.client.responses.parse.call_count == 2


@pytest.mark.parametrize("count", [-1, True, 0.5])
def test_invalid_expected_completed_calls(env, count):
    with pytest.raises(ValueError, match="Invalid approved starting count"):
        benchmark_runner.run(
            env.service,
            **approved(env.service, **env.options),
            expected_completed_calls=count,
        )
    env.client.responses.parse.assert_not_called()


@pytest.mark.parametrize("suffix", [".tmp", ".guard.tmp"])
@pytest.mark.parametrize("expected_completed_calls", [0, None])
def test_approved_batch_rejects_temporary_companions(
    env, suffix, expected_completed_calls
):
    options = approved(env.service, **env.options)
    companion = Path(str(options["checkpoint"]) + suffix)
    companion.write_text("interrupted")
    with pytest.raises(ValueError, match="Unresolved checkpoint temporary file"):
        benchmark_runner.run(
            env.service, **options, expected_completed_calls=expected_completed_calls
        )
    env.client.responses.parse.assert_not_called()
    assert companion.read_text() == "interrupted"


def test_git_checkpoint_denied_before_lock_or_dispatch(env, tmp_path):
    repo = tmp_path / "other"
    repo.mkdir()
    (repo / ".git").mkdir()
    env.options["checkpoint"] = repo / "private" / "checkpoint.json"
    with pytest.raises(ValueError, match="outside Git"):
        run(env.service, **env.options)
    assert not (repo / "private").exists()
    env.client.responses.parse.assert_not_called()
    assert env.budget.committed_pln == 0


@pytest.mark.parametrize(
    ("case", "failure", "schema_valid"),
    [
        ("valid", None, True),
        ("foreign", "invalid_source", True),
        ("empty", "provider_error", None),
        ("no_findings", "invalid_schema", False),
        ("truncated", "provider_error", None),
        ("broken_json", "invalid_schema", False),
        ("no_usage", "invalid_schema", False),
        ("bad_total", "usage_unavailable", True),
        ("bad_cache", "invalid_schema", False),
        ("bad_reasoning", "provider_error", None),
    ],
)
def test_sdk_settlement_is_independent_of_assessment(
    isolated_plan, tmp_path, case, failure, schema_valid, capsys, caplog
):
    """One HTTP exchange, one durable ledger entry, no rejected text in the run."""
    from scientific_benchmark.operator_preview import BUDGET

    env = isolated_plan
    budget = BudgetController(tmp_path / "usage.sqlite3", BUDGET)
    env.service._budget = budget
    requests = []
    uncertain = case in {"no_usage", "bad_total", "bad_cache", "bad_reasoning"}
    incomplete = case in {"truncated", "bad_reasoning"}
    status = "incomplete" if incomplete else "completed"
    assessment = env.client.responses.parse.return_value.output_parsed.model_dump(
        mode="json"
    )
    if case == "foreign":
        assessment["assessed_block_ids"] = ["foreign"]
    if schema_valid is False:
        assessment["status"] = "issues_detected"
    if failure:
        assessment["summary"] = "PRIVATE_REJECTED_TEXT"
    text = json.dumps(assessment)
    if incomplete or case == "broken_json":
        text = text[:-1]
    message = {
        "type": "message",
        "role": "assistant",
        "id": "msg_mock",
        "status": status,
        "content": [{"type": "output_text", "annotations": [], "text": text}],
    }

    def respond(request):
        requests.append(request)
        return httpx.Response(
            200,
            json={
                "id": "resp_mock",
                "object": "response",
                "model": "offline",
                "status": status,
                "output": [] if case == "empty" else [message],
                "usage": None
                if case == "no_usage"
                else {
                    "input_tokens": 1000,
                    "output_tokens": 500,
                    "total_tokens": 1501 if case == "bad_total" else 1500,
                    "input_tokens_details": {
                        "cached_tokens": 950 if case == "bad_cache" else 200,
                        "cache_write_tokens": 100,
                    },
                    "output_tokens_details": {
                        "reasoning_tokens": 501 if case == "bad_reasoning" else 300
                    },
                },
            },
        )

    with OpenAI(
        api_key="offline-test",
        base_url="https://api.openai.com/v1",
        timeout=120.0,
        max_retries=0,
        http_client=httpx.Client(
            transport=httpx.MockTransport(respond), trust_env=False
        ),
    ) as sdk:
        env.service._provider = OpenAIProvider(model_id="test-model", client=sdk)
        options = dict(env.options)
        options.pop("approved_pin")
        options = approved(env.service, **options)
        state = benchmark_runner.run(env.service, **options)
        assert adjudication.read_checkpoint(options["checkpoint"]) == state
        row = state["records"][0]
        if failure:
            assert state["run_status"] == "stopped"
            assert row["status"] == "unresolved"
            assert row["failure"] == failure
            assert "response" not in row
            with pytest.raises(ValueError, match="Unresolved"):
                benchmark_runner.run(env.service, **options)
        else:
            assert row["status"] == "completed"
        assert len(requests) == 1
        assert row["schema_valid"] is schema_valid

    reopened = BudgetController.open_existing(budget.database_path, BUDGET)
    assert reopened.availability()[1] is uncertain
    with reopened._connect() as db:
        entries = db.execute(
            "SELECT status, actual_input_tokens, actual_output_tokens, "
            "cached_tokens, cache_write_tokens, reasoning_tokens FROM budget_entries"
        ).fetchall()
    if uncertain:
        assert row["estimated_cost_pln"] is None
        assert reopened.committed_pln == Decimal("0.500280")
        assert entries == [("uncertain", None, None, None, None, None)]
    else:
        assert row["phase"] == "response_received"
        # 700 ordinary + 200 cached + 100 written. Reasoning is part of 500 output.
        assert (
            Decimal(row["estimated_cost_pln"])
            == reopened.committed_pln
            == Decimal("0.036685")
        )
        assert entries == [("settled", 1000, 500, 200, 100, 300)]
    assert "PRIVATE_REJECTED_TEXT" not in json.dumps(state) + caplog.text + str(
        capsys.readouterr()
    )
