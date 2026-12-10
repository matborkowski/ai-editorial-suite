"""Persistent, concurrency-safe budget reservations for external LLM calls.

Prices and FX are deployment configuration and must be verified against the
provider's current API pricing before enabling live requests. This module
never performs network access.
"""

import sqlite3
import uuid
from contextlib import closing, contextmanager
from dataclasses import dataclass
from decimal import ROUND_CEILING, Decimal, InvalidOperation
from pathlib import Path


class BudgetError(RuntimeError):
    """Sanitized budget-control failure."""


@dataclass(frozen=True)
class TokenPrice:
    input_usd_per_million: Decimal
    output_usd_per_million: Decimal
    cached_input_usd_per_million: Decimal | None = None
    cache_write_usd_per_million: Decimal | None = None

    def __post_init__(self):
        for price in (
            self.input_usd_per_million,
            self.output_usd_per_million,
        ):
            if not isinstance(price, Decimal) or not price.is_finite() or price < 0:
                raise ValueError("Token prices must be finite nonnegative decimals")

        for price in (
            self.cached_input_usd_per_million,
            self.cache_write_usd_per_million,
        ):
            if price is not None and (
                not isinstance(price, Decimal) or not price.is_finite() or price < 0
            ):
                raise ValueError("Invalid cache token price")

        if (self.cached_input_usd_per_million is None) != (
            self.cache_write_usd_per_million is None
        ):
            raise ValueError("Both cache prices must be configured together")


@dataclass(frozen=True)
class BudgetConfig:
    limit_pln: Decimal
    usd_to_pln: Decimal
    price: TokenPrice
    reserve_output_tokens: int = 4096

    def __post_init__(self):
        for value in (self.limit_pln, self.usd_to_pln):
            if not isinstance(value, Decimal) or not value.is_finite() or value <= 0:
                raise ValueError(
                    "Budget limit and exchange rate must be finite and positive"
                )
        if not isinstance(self.price, TokenPrice):
            raise ValueError("Token price configuration required")
        if (
            type(self.reserve_output_tokens) is not int
            or self.reserve_output_tokens < 1
        ):
            raise ValueError("Output token reservation must be positive")


@dataclass(frozen=True)
class BudgetReservation:
    reservation_id: str
    reserved_pln: Decimal


def _money(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.000001"), rounding=ROUND_CEILING)


class BudgetController:
    """SQLite-backed budget ledger using transactional reservations.

    Keep the database on a local persistent disk, not a temporary directory.
    All processes sharing this budget must use the same database path.
    """

    def __init__(self, database_path: str | Path, config: BudgetConfig):
        self.database_path = str(database_path)
        self.config = config
        Path(self.database_path).parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS budget_entries (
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

            self._migrate_schema(connection)

    @staticmethod
    def _migrate_schema(connection):
        existing = {
            row[1] for row in connection.execute("PRAGMA table_info(budget_entries)")
        }

        columns = (
            "actual_input_tokens",
            "actual_output_tokens",
            "cached_tokens",
            "cache_write_tokens",
            "reasoning_tokens",
        )

        for column in columns:
            if column not in existing:
                connection.execute(
                    f"ALTER TABLE budget_entries ADD COLUMN {column} INTEGER"
                )

        if "dispatch_started" not in existing:
            connection.execute(
                "ALTER TABLE budget_entries ADD COLUMN "
                "dispatch_started INTEGER NOT NULL DEFAULT 0 "
                "CHECK (dispatch_started IN (0, 1))"
            )
            # Legacy pending reservations may have reached the API.
            connection.execute(
                "UPDATE budget_entries SET dispatch_started = 1 "
                "WHERE status = 'reserved'"
            )

    @contextmanager
    def _connect(self):
        """Close the connection after transaction commit or rollback."""
        with closing(sqlite3.connect(self.database_path, timeout=30)) as connection:
            with connection:
                connection.execute("PRAGMA busy_timeout = 30000")
                yield connection

    def estimate_pln(
        self,
        input_tokens: int,
        output_tokens: int,
        *,
        cached_tokens: int | None = None,
        cache_write_tokens: int | None = None,
    ) -> Decimal:
        if any(type(n) is not int or n < 0 for n in (input_tokens, output_tokens)):
            raise ValueError("Token counts must be nonnegative integers")

        for n in (cached_tokens, cache_write_tokens):
            if n is not None and (type(n) is not int or n < 0):
                raise ValueError("Invalid cache token count")

        cached = cached_tokens or 0
        written = cache_write_tokens or 0

        if cached + written > input_tokens:
            raise ValueError("Cache tokens exceed input tokens")

        price = self.config.price

        if price.cached_input_usd_per_million is None:
            if cached or written:
                raise ValueError("Cache pricing is not configured")

            input_cost = Decimal(input_tokens) * price.input_usd_per_million
        else:
            remaining = input_tokens - cached - written

            possible_rates = [price.input_usd_per_million]

            if cached_tokens is None:
                possible_rates.append(price.cached_input_usd_per_million)

            if cache_write_tokens is None:
                possible_rates.append(price.cache_write_usd_per_million)

            input_cost = (
                Decimal(remaining) * max(possible_rates)
                + Decimal(cached) * price.cached_input_usd_per_million
                + Decimal(written) * price.cache_write_usd_per_million
            )

        output_cost = Decimal(output_tokens) * price.output_usd_per_million

        usd = (input_cost + output_cost) / Decimal(1_000_000)

        return _money(usd * self.config.usd_to_pln)

    @staticmethod
    def _validate_money(value) -> Decimal:
        try:
            amount = Decimal(value)
        except (InvalidOperation, TypeError, ValueError):
            raise BudgetError("Invalid budget ledger amount") from None

        if not amount.is_finite() or amount < 0:
            raise BudgetError("Invalid budget ledger amount")

        return amount

    def _committed_total(self, connection) -> Decimal:
        rows = connection.execute(
            """
            SELECT reserved_pln, actual_pln, status
            FROM budget_entries
            """
        ).fetchall()

        total = Decimal("0")

        for reserved, actual, status in rows:
            reserved_amount = self._validate_money(reserved)

            if status == "settled":
                total += self._validate_money(actual)
            elif status in {"reserved", "uncertain"}:
                if actual is not None:
                    raise BudgetError("Invalid budget ledger state")
                total += reserved_amount
            else:
                raise BudgetError("Invalid budget ledger state")

        return total

    def reserve(
        self, *, input_tokens: int, output_tokens: int | None = None
    ) -> BudgetReservation:
        output = (
            self.config.reserve_output_tokens
            if output_tokens is None
            else output_tokens
        )
        amount = self.estimate_pln(input_tokens, output)
        reservation_id = str(uuid.uuid4())

        try:
            with self._connect() as connection:
                connection.execute("BEGIN IMMEDIATE")
                rows = connection.execute(
                    "SELECT reserved_pln, actual_pln, status, "
                    "dispatch_started FROM budget_entries"
                ).fetchall()
                if any(
                    status == "uncertain"
                    or (status == "reserved" and started == 1)
                    or (
                        status == "settled"
                        and self._validate_money(actual)
                        > self._validate_money(reserved)
                    )
                    for reserved, actual, status, started in rows
                ):
                    raise BudgetError("Budget ledger requires reconciliation")
                committed = self._committed_total(connection)
                if committed + amount > self.config.limit_pln:
                    connection.rollback()
                    raise BudgetError("Project API budget limit would be exceeded")
                connection.execute(
                    """
                    INSERT INTO budget_entries
                    (reservation_id, reserved_pln, status, input_tokens, output_tokens)
                    VALUES (?, ?, 'reserved', ?, ?)
                    """,
                    (reservation_id, str(amount), input_tokens, output),
                )
                connection.commit()
        except (sqlite3.Error, InvalidOperation):
            raise BudgetError("Budget reservation could not be recorded") from None

        return BudgetReservation(reservation_id, amount)

    def begin_dispatch(self, reservation: BudgetReservation) -> None:
        """Persist dispatch intent before any external request."""
        try:
            with self._connect() as connection:
                connection.execute("BEGIN IMMEDIATE")

                rows = connection.execute(
                    "SELECT reserved_pln, actual_pln, status, "
                    "dispatch_started FROM budget_entries"
                ).fetchall()

                if any(
                    status == "uncertain"
                    or (status == "reserved" and started == 1)
                    or (
                        status == "settled"
                        and self._validate_money(actual)
                        > self._validate_money(reserved)
                    )
                    for reserved, actual, status, started in rows
                ):
                    raise BudgetError("Budget ledger requires reconciliation")

                if self._committed_total(connection) > self.config.limit_pln:
                    raise BudgetError("Project API budget limit would be exceeded")

                cursor = connection.execute(
                    """
                    UPDATE budget_entries
                    SET dispatch_started = 1
                    WHERE reservation_id = ?
                      AND status = 'reserved'
                      AND dispatch_started = 0
                    """,
                    (reservation.reservation_id,),
                )

                if cursor.rowcount != 1:
                    raise BudgetError("Budget reservation is not active")

                connection.commit()

        except (sqlite3.Error, InvalidOperation):
            raise BudgetError("API dispatch intent could not be recorded") from None

    def settle(
        self,
        reservation: BudgetReservation,
        *,
        input_tokens: int,
        output_tokens: int,
        cached_tokens: int | None = None,
        cache_write_tokens: int | None = None,
        reasoning_tokens: int | None = None,
    ) -> Decimal:
        actual = self.estimate_pln(
            input_tokens,
            output_tokens,
            cached_tokens=cached_tokens,
            cache_write_tokens=cache_write_tokens,
        )

        if reasoning_tokens is not None and (
            type(reasoning_tokens) is not int
            or reasoning_tokens < 0
            or reasoning_tokens > output_tokens
        ):
            raise ValueError("Invalid reasoning token count")

        try:
            with self._connect() as connection:
                connection.execute("BEGIN IMMEDIATE")
                row = connection.execute(
                    "SELECT status, reserved_pln FROM budget_entries WHERE reservation_id = ?",
                    (reservation.reservation_id,),
                ).fetchone()

                if row is None or row[0] != "reserved":
                    connection.rollback()
                    raise BudgetError("Budget reservation is not active")

                connection.execute(
                    """
                    UPDATE budget_entries
                    SET actual_pln = ?,
                        status = 'settled',
                        actual_input_tokens = ?,
                        actual_output_tokens = ?,
                        cached_tokens = ?,
                        cache_write_tokens = ?,
                        reasoning_tokens = ?
                    WHERE reservation_id = ?
                    """,
                    (
                        str(actual),
                        input_tokens,
                        output_tokens,
                        cached_tokens,
                        cache_write_tokens,
                        reasoning_tokens,
                        reservation.reservation_id,
                    ),
                )
                connection.commit()

        except sqlite3.Error:
            raise BudgetError("Actual API usage could not be recorded") from None

        if actual > Decimal(row[1]):
            raise BudgetError(
                "Actual cost exceeded reservation; reconciliation required"
            )

        return actual

    def mark_uncertain(self, reservation: BudgetReservation) -> None:
        """Keep the reservation charged when request billing is unknown."""
        try:
            with self._connect() as connection:
                cursor = connection.execute(
                    """
                    UPDATE budget_entries SET status = 'uncertain'
                    WHERE reservation_id = ? AND status = 'reserved'
                    """,
                    (reservation.reservation_id,),
                )
                if cursor.rowcount != 1:
                    raise BudgetError("Budget reservation is not active")
        except sqlite3.Error:
            raise BudgetError("Uncertain API usage could not be recorded") from None

    @property
    def committed_pln(self) -> Decimal:
        try:
            with self._connect() as connection:
                return self._committed_total(connection)
        except (sqlite3.Error, InvalidOperation):
            raise BudgetError("Budget ledger could not be read") from None

    @property
    def remaining_pln(self) -> Decimal:
        return self.config.limit_pln - self.committed_pln
