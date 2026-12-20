import json
from dataclasses import replace
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from scientific_benchmark import benchmark_runner
from scientific_benchmark.adjudication import finalize, prepare
from scientific_benchmark.benchmark_runner import load_cases, to_context
from scientific_benchmark.evaluation import evaluate
from src.editorial_pipeline.privacy_models import DataClassification, ProcessingRequest
from src.editorial_pipeline.screening.budget_controller import (
    BudgetConfig,
    BudgetController,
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
    assert prepare(state) == expected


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
