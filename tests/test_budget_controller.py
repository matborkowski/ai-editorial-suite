from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal

import pytest

from src.editorial_pipeline.screening.budget_controller import (
    BudgetConfig,
    BudgetController,
    BudgetError,
    TokenPrice,
)


@pytest.fixture
def config():
    return BudgetConfig(
        limit_pln=Decimal("100"),
        usd_to_pln=Decimal("4"),
        price=TokenPrice(
            input_usd_per_million=Decimal("2"),
            output_usd_per_million=Decimal("10"),
        ),
        reserve_output_tokens=4096,
    )


def test_estimate_uses_configured_prices_and_fx(tmp_path, config):
    controller = BudgetController(tmp_path / "budget.sqlite3", config)
    assert controller.estimate_pln(15000, 5000) == Decimal("0.320000")


def test_reservation_reduces_remaining_budget(tmp_path, config):
    controller = BudgetController(tmp_path / "budget.sqlite3", config)
    reservation = controller.reserve(input_tokens=10000, output_tokens=1000)
    assert reservation.reserved_pln > 0
    assert controller.remaining_pln == Decimal("100") - reservation.reserved_pln


def test_settlement_reconciles_actual_usage(tmp_path, config):
    controller = BudgetController(tmp_path / "budget.sqlite3", config)
    reservation = controller.reserve(input_tokens=10000, output_tokens=4096)
    actual = controller.settle(reservation, input_tokens=5000, output_tokens=1000)
    assert actual < reservation.reserved_pln
    assert controller.committed_pln == actual


def test_uncertain_call_keeps_full_reservation(tmp_path, config):
    controller = BudgetController(tmp_path / "budget.sqlite3", config)
    reservation = controller.reserve(input_tokens=10000)
    controller.mark_uncertain(reservation)
    assert controller.committed_pln == reservation.reserved_pln


def test_budget_limit_blocks_before_dispatch(tmp_path):
    small = BudgetConfig(
        limit_pln=Decimal("0.001"),
        usd_to_pln=Decimal("4"),
        price=TokenPrice(Decimal("2"), Decimal("10")),
        reserve_output_tokens=4096,
    )
    controller = BudgetController(tmp_path / "budget.sqlite3", small)
    with pytest.raises(BudgetError, match="limit"):
        controller.reserve(input_tokens=10000)


def test_reservation_survives_controller_restart(tmp_path, config):
    path = tmp_path / "budget.sqlite3"
    first = BudgetController(path, config)
    reservation = first.reserve(input_tokens=10000)
    second = BudgetController(path, config)
    assert second.committed_pln == reservation.reserved_pln


def test_double_settlement_is_rejected(tmp_path, config):
    controller = BudgetController(tmp_path / "budget.sqlite3", config)
    reservation = controller.reserve(input_tokens=10000)
    controller.settle(reservation, input_tokens=1000, output_tokens=1000)
    with pytest.raises(BudgetError, match="not active"):
        controller.settle(reservation, input_tokens=1000, output_tokens=1000)


def test_concurrent_reservations_cannot_exceed_budget(tmp_path):
    config = BudgetConfig(
        limit_pln=Decimal("0.50"),
        usd_to_pln=Decimal("4"),
        price=TokenPrice(Decimal("2"), Decimal("10")),
        reserve_output_tokens=4096,
    )
    path = tmp_path / "budget.sqlite3"
    controller = BudgetController(path, config)

    def attempt(_):
        try:
            controller.reserve(input_tokens=10000)
            return True
        except BudgetError:
            return False

    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(attempt, range(8)))
    assert sum(results) == 2
    assert controller.committed_pln == Decimal("0.487680")
    assert controller.committed_pln <= config.limit_pln


def test_negative_token_count_is_rejected(tmp_path, config):
    controller = BudgetController(tmp_path / "budget.sqlite3", config)
    with pytest.raises(ValueError):
        controller.estimate_pln(-1, 100)


def test_invalid_price_is_rejected():
    with pytest.raises(ValueError):
        TokenPrice(Decimal("-1"), Decimal("2"))


@pytest.mark.parametrize(
    "value", [Decimal("NaN"), Decimal("Infinity"), Decimal("-Infinity")]
)
def test_nonfinite_price_rejected(value):
    with pytest.raises(ValueError):
        TokenPrice(value, Decimal("10"))
    with pytest.raises(ValueError):
        TokenPrice(Decimal("2"), value)


@pytest.mark.parametrize(
    "value", [Decimal("NaN"), Decimal("Infinity"), Decimal("-Infinity")]
)
def test_nonfinite_budget_parameters_rejected(config, value):
    with pytest.raises(ValueError):
        BudgetConfig(value, config.usd_to_pln, config.price)
    with pytest.raises(ValueError):
        BudgetConfig(config.limit_pln, value, config.price)


@pytest.mark.parametrize("value", [True, 1.5, Decimal("1"), "1"])
def test_noninteger_token_counts_rejected(tmp_path, config, value):
    controller = BudgetController(tmp_path / "budget.sqlite3", config)
    with pytest.raises(ValueError):
        controller.estimate_pln(value, 1)
    with pytest.raises(ValueError):
        controller.reserve(input_tokens=1, output_tokens=value)


def test_uncertain_billing_blocks_new_reservations_after_restart(tmp_path, config):
    path = tmp_path / "budget.sqlite3"
    controller = BudgetController(path, config)
    reservation = controller.reserve(input_tokens=10000)
    controller.mark_uncertain(reservation)
    restarted = BudgetController(path, config)
    assert restarted.committed_pln == reservation.reserved_pln
    with pytest.raises(BudgetError, match="reconciliation"):
        restarted.reserve(input_tokens=1)


def test_overrun_records_actual_cost_and_blocks_after_restart(tmp_path, config):
    path = tmp_path / "budget.sqlite3"
    controller = BudgetController(path, config)
    reservation = controller.reserve(input_tokens=100, output_tokens=100)
    actual = controller.estimate_pln(10000, 1000)
    with pytest.raises(BudgetError, match="exceeded reservation"):
        controller.settle(reservation, input_tokens=10000, output_tokens=1000)
    restarted = BudgetController(path, config)
    assert restarted.committed_pln == actual
    with pytest.raises(BudgetError, match="reconciliation"):
        restarted.reserve(input_tokens=1)


def test_normal_settlement_allows_next_reservation(tmp_path, config):
    controller = BudgetController(tmp_path / "budget.sqlite3", config)
    reservation = controller.reserve(input_tokens=10000)
    actual = controller.settle(reservation, input_tokens=1000, output_tokens=100)
    second = controller.reserve(input_tokens=10000)
    assert controller.committed_pln == actual + second.reserved_pln


@pytest.mark.parametrize("value", [True, 1.5, 0, -1])
def test_invalid_output_reservation_rejected(config, value):
    with pytest.raises(ValueError):
        BudgetConfig(config.limit_pln, config.usd_to_pln, config.price, value)
