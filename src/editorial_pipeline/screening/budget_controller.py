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

    def __post_init__(self):
        if self.input_usd_per_million < 0 or self.output_usd_per_million < 0:
            raise ValueError("Token prices cannot be negative")


@dataclass(frozen=True)
class BudgetConfig:
    limit_pln: Decimal
    usd_to_pln: Decimal
    price: TokenPrice
    reserve_output_tokens: int = 4096

    def __post_init__(self):
        if self.limit_pln <= 0 or self.usd_to_pln <= 0:
            raise ValueError("Budget limit and exchange rate must be positive")
        if self.reserve_output_tokens < 1:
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

    @contextmanager
    def _connect(self):
        """Close the connection after transaction commit or rollback."""
        with closing(sqlite3.connect(self.database_path, timeout=30)) as connection:
            with connection:
                connection.execute("PRAGMA busy_timeout = 30000")
                yield connection

    def estimate_pln(self, input_tokens: int, output_tokens: int) -> Decimal:
        if input_tokens < 0 or output_tokens < 0:
            raise ValueError("Token counts cannot be negative")
        usd = (
            Decimal(input_tokens) * self.config.price.input_usd_per_million
            + Decimal(output_tokens) * self.config.price.output_usd_per_million
        ) / Decimal(1_000_000)
        return _money(usd * self.config.usd_to_pln)

    def _committed_total(self, connection) -> Decimal:
        rows = connection.execute(
            """
            SELECT reserved_pln, actual_pln, status
            FROM budget_entries
            """
        ).fetchall()
        total = Decimal("0")
        for reserved, actual, status in rows:
            if status == "settled":
                total += Decimal(actual)
            else:
                # Unknown or in-flight calls retain their full reservation.
                total += Decimal(reserved)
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
        except sqlite3.Error:
            raise BudgetError("Budget reservation could not be recorded") from None

        return BudgetReservation(reservation_id, amount)

    def settle(
        self,
        reservation: BudgetReservation,
        *,
        input_tokens: int,
        output_tokens: int,
    ) -> Decimal:
        actual = self.estimate_pln(input_tokens, output_tokens)
        try:
            with self._connect() as connection:
                connection.execute("BEGIN IMMEDIATE")
                row = connection.execute(
                    "SELECT status FROM budget_entries WHERE reservation_id = ?",
                    (reservation.reservation_id,),
                ).fetchone()
                if row is None or row[0] != "reserved":
                    connection.rollback()
                    raise BudgetError("Budget reservation is not active")
                connection.execute(
                    """
                    UPDATE budget_entries
                    SET actual_pln = ?, status = 'settled'
                    WHERE reservation_id = ?
                    """,
                    (str(actual), reservation.reservation_id),
                )
                connection.commit()
        except sqlite3.Error:
            raise BudgetError("Actual API usage could not be recorded") from None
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
