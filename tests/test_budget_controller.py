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
    actual = controller.settle(
        reservation, input_tokens=5000, output_tokens=1000
    )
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
