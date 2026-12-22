import sqlite3
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import replace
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


@pytest.fixture
def cache_config():
    return BudgetConfig(
        limit_pln=Decimal("100"),
        usd_to_pln=Decimal("5.50"),
        price=TokenPrice(
            input_usd_per_million=Decimal("2"),
            output_usd_per_million=Decimal("10"),
            cached_input_usd_per_million=Decimal("0.10"),
            cache_write_usd_per_million=Decimal("2.50"),
        ),
    )


@pytest.mark.parametrize(
    "cached,written,expected",
    [
        (0, 0, "0.047751"),
        (0, 1271, "0.051247"),
        (1271, 0, "0.034470"),
        (None, None, "0.051247"),
        (0, None, "0.051247"),
        (None, 0, "0.047751"),
    ],
)
def test_cache_aware_cost_estimate(tmp_path, cache_config, cached, written, expected):
    controller = BudgetController(tmp_path / "budget.sqlite3", cache_config)
    assert controller.estimate_pln(
        1271,
        614,
        cached_tokens=cached,
        cache_write_tokens=written,
    ) == Decimal(expected)


def test_mixed_cache_cost(tmp_path, cache_config):
    controller = BudgetController(tmp_path / "budget.sqlite3", cache_config)
    assert controller.estimate_pln(
        2000,
        600,
        cached_tokens=500,
        cache_write_tokens=1000,
    ) == Decimal("0.052525")


def test_cache_aware_reservation(tmp_path, cache_config):
    controller = BudgetController(tmp_path / "budget.sqlite3", cache_config)
    reservation = controller.reserve(
        input_tokens=20000,
        output_tokens=4096,
    )
    assert reservation.reserved_pln == Decimal("0.500280")


@pytest.mark.parametrize("value", [-1, True, 1.5, "10"])
def test_invalid_cache_token_count(tmp_path, cache_config, value):
    controller = BudgetController(tmp_path / "budget.sqlite3", cache_config)

    for field in ("cached_tokens", "cache_write_tokens"):
        with pytest.raises(ValueError):
            controller.estimate_pln(1000, 500, **{field: value})


def test_cache_counts_cannot_exceed_input(tmp_path, cache_config):
    controller = BudgetController(tmp_path / "budget.sqlite3", cache_config)

    with pytest.raises(ValueError):
        controller.estimate_pln(
            1000,
            500,
            cached_tokens=600,
            cache_write_tokens=500,
        )


@pytest.mark.parametrize(
    "value",
    [
        Decimal("-1"),
        Decimal("NaN"),
        Decimal("Infinity"),
        Decimal("-Infinity"),
        2.5,
    ],
)
def test_invalid_cache_price(value):
    with pytest.raises(ValueError):
        TokenPrice(
            Decimal("2"),
            Decimal("10"),
            value,
            Decimal("2.50"),
        )

    with pytest.raises(ValueError):
        TokenPrice(
            Decimal("2"),
            Decimal("10"),
            Decimal("0.10"),
            value,
        )


def test_partial_cache_price_configuration_rejected():
    with pytest.raises(ValueError):
        TokenPrice(
            Decimal("2"),
            Decimal("10"),
            cached_input_usd_per_million=Decimal("0.10"),
        )


def test_legacy_config_rejects_unpriced_cache_usage(tmp_path, config):
    controller = BudgetController(tmp_path / "budget.sqlite3", config)

    with pytest.raises(ValueError):
        controller.estimate_pln(
            1000,
            500,
            cached_tokens=100,
        )


MIGRATION_COLUMNS = {
    "actual_input_tokens",
    "actual_output_tokens",
    "cached_tokens",
    "cache_write_tokens",
    "reasoning_tokens",
}


def test_new_ledger_has_usage_columns(tmp_path, config):
    path = tmp_path / "budget.sqlite3"
    BudgetController(path, config)

    with closing(sqlite3.connect(path)) as connection, connection:
        columns = {
            row[1] for row in connection.execute("PRAGMA table_info(budget_entries)")
        }

    assert MIGRATION_COLUMNS <= columns


def test_legacy_ledger_migration(tmp_path, config):
    path = tmp_path / "budget.sqlite3"

    with closing(sqlite3.connect(path)) as connection, connection:
        connection.execute(
            """
            CREATE TABLE budget_entries (
                reservation_id TEXT PRIMARY KEY,
                reserved_pln TEXT NOT NULL,
                actual_pln TEXT,
                status TEXT NOT NULL CHECK (
                    status IN ('reserved', 'settled', 'uncertain')
                ),
                input_tokens INTEGER NOT NULL,
                output_tokens INTEGER NOT NULL
            )
            """
        )
        connection.execute(
            """
            INSERT INTO budget_entries
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                "historical-m001",
                "0.445280",
                "0.047751",
                "settled",
                20000,
                4096,
            ),
        )

    controller = BudgetController(path, config)

    with closing(sqlite3.connect(path)) as connection, connection:
        row = connection.execute(
            """
            SELECT reserved_pln, actual_pln, status,
                   input_tokens, output_tokens,
                   actual_input_tokens, actual_output_tokens,
                   cached_tokens, cache_write_tokens,
                   reasoning_tokens
            FROM budget_entries
            """
        ).fetchone()

    assert row == (
        "0.445280",
        "0.047751",
        "settled",
        20000,
        4096,
        None,
        None,
        None,
        None,
        None,
    )

    assert controller.committed_pln == Decimal("0.047751")


def test_ledger_migration_is_idempotent(tmp_path, config):
    path = tmp_path / "budget.sqlite3"

    first = BudgetController(path, config)
    reservation = first.reserve(input_tokens=1000)

    second = BudgetController(path, config)
    third = BudgetController(path, config)

    assert second.committed_pln == reservation.reserved_pln
    assert third.committed_pln == reservation.reserved_pln

    with closing(sqlite3.connect(path)) as connection, connection:
        columns = [
            row[1] for row in connection.execute("PRAGMA table_info(budget_entries)")
        ]

    for column in MIGRATION_COLUMNS:
        assert columns.count(column) == 1


def test_settlement_records_detailed_usage(tmp_path, cache_config):
    path = tmp_path / "budget.sqlite3"
    controller = BudgetController(path, cache_config)

    reservation = controller.reserve(input_tokens=20000)

    actual = controller.settle(
        reservation,
        input_tokens=2000,
        output_tokens=600,
        cached_tokens=500,
        cache_write_tokens=1000,
        reasoning_tokens=300,
    )

    assert actual == Decimal("0.052525")
    assert controller.committed_pln == actual

    with controller._connect() as connection:
        row = connection.execute(
            """
            SELECT reserved_pln, actual_pln, status,
                   input_tokens, output_tokens,
                   actual_input_tokens, actual_output_tokens,
                   cached_tokens, cache_write_tokens,
                   reasoning_tokens
            FROM budget_entries
            """
        ).fetchone()

    assert row == (
        "0.500280",
        "0.052525",
        "settled",
        20000,
        4096,
        2000,
        600,
        500,
        1000,
        300,
    )


def test_settlement_preserves_missing_details(tmp_path, cache_config):
    controller = BudgetController(tmp_path / "budget.sqlite3", cache_config)

    reservation = controller.reserve(input_tokens=20000)

    actual = controller.settle(
        reservation,
        input_tokens=1271,
        output_tokens=614,
    )

    assert actual == Decimal("0.051247")

    with controller._connect() as connection:
        row = connection.execute(
            """
            SELECT actual_input_tokens, actual_output_tokens,
                   cached_tokens, cache_write_tokens, reasoning_tokens
            FROM budget_entries
            """
        ).fetchone()

    assert row == (1271, 614, None, None, None)


def test_settlement_preserves_explicit_zero_details(tmp_path, cache_config):
    controller = BudgetController(tmp_path / "budget.sqlite3", cache_config)

    reservation = controller.reserve(input_tokens=20000)

    actual = controller.settle(
        reservation,
        input_tokens=1271,
        output_tokens=614,
        cached_tokens=0,
        cache_write_tokens=0,
        reasoning_tokens=0,
    )

    assert actual == Decimal("0.047751")

    with controller._connect() as connection:
        row = connection.execute(
            """
            SELECT cached_tokens, cache_write_tokens, reasoning_tokens
            FROM budget_entries
            """
        ).fetchone()

    assert row == (0, 0, 0)


@pytest.mark.parametrize("value", [-1, True, 1.5, "10", 615])
def test_settlement_rejects_invalid_reasoning(tmp_path, cache_config, value):
    controller = BudgetController(tmp_path / "budget.sqlite3", cache_config)

    reservation = controller.reserve(input_tokens=20000)

    with pytest.raises(ValueError):
        controller.settle(
            reservation,
            input_tokens=1271,
            output_tokens=614,
            reasoning_tokens=value,
        )

    assert controller.committed_pln == reservation.reserved_pln

    with controller._connect() as connection:
        row = connection.execute(
            "SELECT status, actual_pln FROM budget_entries"
        ).fetchone()

    assert row == ("reserved", None)


def test_legacy_settlement_records_actual_tokens(tmp_path, config):
    controller = BudgetController(tmp_path / "budget.sqlite3", config)

    reservation = controller.reserve(input_tokens=20000)

    actual = controller.settle(
        reservation,
        input_tokens=1000,
        output_tokens=500,
    )

    assert actual == Decimal("0.028000")

    with controller._connect() as connection:
        row = connection.execute(
            """
            SELECT actual_input_tokens, actual_output_tokens,
                   cached_tokens, cache_write_tokens, reasoning_tokens
            FROM budget_entries
            """
        ).fetchone()

    assert row == (1000, 500, None, None, None)


def test_dispatch_blocks_new_reservations(tmp_path, config):
    controller = BudgetController(tmp_path / "budget.sqlite3", config)
    reservation = controller.reserve(input_tokens=10000)
    controller.begin_dispatch(reservation)

    with pytest.raises(BudgetError, match="reconciliation"):
        controller.reserve(input_tokens=10000)


def test_dispatch_block_survives_restart(tmp_path, config):
    path = tmp_path / "budget.sqlite3"
    controller = BudgetController(path, config)
    reservation = controller.reserve(input_tokens=10000)
    controller.begin_dispatch(reservation)

    restarted = BudgetController(path, config)

    with pytest.raises(BudgetError, match="reconciliation"):
        restarted.reserve(input_tokens=10000)

    assert restarted.committed_pln == reservation.reserved_pln


def test_settlement_releases_dispatch_block(tmp_path, config):
    controller = BudgetController(tmp_path / "budget.sqlite3", config)
    reservation = controller.reserve(input_tokens=10000)
    controller.begin_dispatch(reservation)

    controller.settle(
        reservation,
        input_tokens=1000,
        output_tokens=500,
    )

    second = controller.reserve(input_tokens=10000)
    controller.begin_dispatch(second)


def test_duplicate_dispatch_is_blocked(tmp_path, config):
    controller = BudgetController(tmp_path / "budget.sqlite3", config)
    reservation = controller.reserve(input_tokens=10000)
    controller.begin_dispatch(reservation)

    with pytest.raises(BudgetError, match="reconciliation"):
        controller.begin_dispatch(reservation)


def test_concurrent_dispatch_is_serialized(tmp_path, config):
    path = tmp_path / "budget.sqlite3"
    controller = BudgetController(path, config)

    reservations = [controller.reserve(input_tokens=10000) for _ in range(8)]

    def attempt(reservation):
        worker = BudgetController(path, config)
        try:
            worker.begin_dispatch(reservation)
            return True
        except BudgetError:
            return False

    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(attempt, reservations))

    assert sum(results) == 1


def test_concurrent_legacy_migration(tmp_path, config):
    path = tmp_path / "legacy.sqlite3"

    with closing(sqlite3.connect(path)) as connection:
        connection.execute(
            """
            CREATE TABLE budget_entries (
                reservation_id TEXT PRIMARY KEY,
                reserved_pln TEXT NOT NULL,
                actual_pln TEXT,
                status TEXT NOT NULL,
                input_tokens INTEGER NOT NULL,
                output_tokens INTEGER NOT NULL
            )
            """
        )
        connection.execute(
            """
            INSERT INTO budget_entries
            VALUES ('legacy', '0.500000', NULL,
                    'reserved', 20000, 4096)
            """
        )
        connection.commit()

    def initialize(_):
        controller = BudgetController(path, config)
        return controller.committed_pln

    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(initialize, range(8)))

    assert results == [Decimal("0.500000")] * 8

    with closing(sqlite3.connect(path)) as connection:
        row = connection.execute(
            "SELECT status, dispatch_started FROM budget_entries"
        ).fetchone()

        columns = [
            item[1] for item in connection.execute("PRAGMA table_info(budget_entries)")
        ]

    assert row == ("reserved", 1)
    assert columns.count("dispatch_started") == 1

    for column in MIGRATION_COLUMNS:
        assert columns.count(column) == 1


def test_sqlite_settlement_write_failure(tmp_path, config):
    path = tmp_path / "budget.sqlite3"
    controller = BudgetController(path, config)
    reservation = controller.reserve(input_tokens=10000)
    controller.begin_dispatch(reservation)

    with closing(sqlite3.connect(path)) as connection:
        connection.execute(
            """
            CREATE TRIGGER reject_updates
            BEFORE UPDATE ON budget_entries
            BEGIN
                SELECT RAISE(ABORT, 'Simulated storage error');
            END
            """
        )
        connection.commit()

    with pytest.raises(BudgetError):
        controller.settle(
            reservation,
            input_tokens=1000,
            output_tokens=500,
        )

    with pytest.raises(BudgetError):
        controller.mark_uncertain(reservation)

    restarted = BudgetController(path, config)

    with pytest.raises(BudgetError, match="reconciliation"):
        restarted.reserve(input_tokens=10000)

    with closing(sqlite3.connect(path)) as connection:
        row = connection.execute(
            """
            SELECT status, dispatch_started, actual_pln
            FROM budget_entries
            """
        ).fetchone()

    assert row == ("reserved", 1, None)


def test_sqlite_dispatch_write_failure(tmp_path, config):
    path = tmp_path / "budget.sqlite3"
    controller = BudgetController(path, config)
    reservation = controller.reserve(input_tokens=10000)

    with closing(sqlite3.connect(path)) as connection:
        connection.execute(
            """
            CREATE TRIGGER reject_dispatch
            BEFORE UPDATE OF dispatch_started ON budget_entries
            BEGIN
                SELECT RAISE(ABORT, 'Simulated dispatch error');
            END
            """
        )
        connection.commit()

    with pytest.raises(BudgetError):
        controller.begin_dispatch(reservation)

    with closing(sqlite3.connect(path)) as connection:
        row = connection.execute(
            "SELECT status, dispatch_started FROM budget_entries"
        ).fetchone()

    assert row == ("reserved", 0)


def test_abrupt_process_exit_preserves_dispatch_block(tmp_path, config):
    path = tmp_path / "budget.sqlite3"

    code = """
import os
import sys
from decimal import Decimal
from src.editorial_pipeline.screening.budget_controller import (
    BudgetController, BudgetConfig, TokenPrice
)

controller = BudgetController(
    sys.argv[1],
    BudgetConfig(
        limit_pln=Decimal("100"),
        usd_to_pln=Decimal("4"),
        price=TokenPrice(Decimal("2"), Decimal("10")),
    ),
)

reservation = controller.reserve(input_tokens=10000)
controller.begin_dispatch(reservation)
os._exit(17)
"""

    result = subprocess.run(
        [sys.executable, "-c", code, str(path)],
        capture_output=True,
        timeout=30,
        check=False,
    )

    assert result.returncode == 17

    restarted = BudgetController(path, config)

    with pytest.raises(BudgetError, match="reconciliation"):
        restarted.reserve(input_tokens=10000)

    assert restarted.committed_pln == Decimal("0.243840")


@pytest.mark.parametrize(
    "value",
    ["-1", "NaN", "Infinity", "-Infinity", "invalid"],
)
def test_invalid_ledger_amount_blocks_reservation(tmp_path, config, value):
    controller = BudgetController(tmp_path / "budget.sqlite3", config)
    reservation = controller.reserve(input_tokens=10000)

    with controller._connect() as connection:
        connection.execute(
            "UPDATE budget_entries SET reserved_pln = ?",
            (value,),
        )

    with pytest.raises(BudgetError, match="Invalid"):
        _ = controller.committed_pln

    with pytest.raises(BudgetError, match="Invalid"):
        controller.reserve(input_tokens=10000)

    with pytest.raises(BudgetError, match="Invalid"):
        controller.begin_dispatch(reservation)


@pytest.mark.parametrize(
    "value",
    [None, "-1", "NaN", "Infinity", "invalid"],
)
def test_invalid_settled_cost_blocks_dispatch(tmp_path, config, value):
    controller = BudgetController(tmp_path / "budget.sqlite3", config)

    first = controller.reserve(input_tokens=10000)
    controller.begin_dispatch(first)
    controller.settle(first, input_tokens=1000, output_tokens=500)

    second = controller.reserve(input_tokens=10000)

    with controller._connect() as connection:
        connection.execute(
            """
            UPDATE budget_entries SET actual_pln = ?
            WHERE reservation_id = ?
            """,
            (value, first.reservation_id),
        )

    with pytest.raises(BudgetError, match="Invalid"):
        controller.begin_dispatch(second)


def test_dispatch_rechecks_current_budget_limit(tmp_path, config):
    controller = BudgetController(tmp_path / "budget.sqlite3", config)

    reservation = controller.reserve(input_tokens=10000)

    controller.config = BudgetConfig(
        limit_pln=Decimal("0.001"),
        usd_to_pln=config.usd_to_pln,
        price=config.price,
    )

    with pytest.raises(BudgetError, match="limit"):
        controller.begin_dispatch(reservation)

    with controller._connect() as connection:
        row = connection.execute(
            "SELECT dispatch_started FROM budget_entries"
        ).fetchone()

    assert row == (0,)


def test_existing_ledger_never_recreated(tmp_path, config):
    path = tmp_path / "shared ledger.sqlite3"
    with pytest.raises(BudgetError):
        BudgetController.open_existing(path, config)
    assert not path.exists()
    controller = BudgetController(path, config)
    assert (
        BudgetController.open_existing(path, config).ledger_id == controller.ledger_id
    )
    path.rename(tmp_path / "original")
    with pytest.raises(BudgetError):
        controller.reserve(input_tokens=1)
    assert not path.exists()
    replacement = BudgetController(path, config)
    assert replacement.ledger_id != controller.ledger_id
    with pytest.raises(BudgetError, match="identity"):
        controller.availability()
    assert replacement.committed_pln == 0


@pytest.mark.parametrize("change", ["fx", "price", "equivalent", "amount"])
def test_dispatch_binds_original_pricing(tmp_path, config, change):
    budget = BudgetController(tmp_path / "budget.db", config)
    reservation = budget.reserve(input_tokens=100, output_tokens=100)
    if change == "fx":
        budget.config = replace(config, usd_to_pln=Decimal("5"))
    elif change == "amount":
        with budget._connect() as con:
            con.execute("UPDATE budget_entries SET reserved_pln='0'")
    else:
        price = TokenPrice(
            Decimal("3"), Decimal("9" if change == "equivalent" else "10")
        )
        budget.config = replace(config, price=price)
    with pytest.raises(BudgetError, match="pricing"):
        budget.begin_dispatch(reservation)
    with budget._connect() as con:
        assert con.execute(
            "SELECT dispatch_started FROM budget_entries"
        ).fetchone() == (0,)


def test_pricing_change_does_not_reprice_settlement(tmp_path, config):
    budget = BudgetController(tmp_path / "budget.db", config)
    reservation = budget.reserve(input_tokens=100)
    budget.begin_dispatch(reservation)
    budget.config = replace(config, usd_to_pln=Decimal("3"))
    with pytest.raises(BudgetError, match="pricing"):
        budget.settle(reservation, input_tokens=100, output_tokens=1)
    assert budget.availability()[1] is True
