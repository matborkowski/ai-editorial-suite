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


class BudgetOverrun(BudgetError):
    """Settlement succeeded, but future dispatch must stop."""

    def __init__(self, actual_pln: Decimal):
        self.actual_pln = actual_pln
        super().__init__("Actual cost exceeded reservation; reconciliation required")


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
    config: BudgetConfig


def _money(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.000001"), rounding=ROUND_CEILING)


class BudgetController:
    """SQLite-backed budget ledger using transactional reservations.

    Keep the database on a local persistent disk, not a temporary directory.
    All processes sharing this budget must use the same database path.
    """

    def __init__(
        self, database_path: str | Path, config: BudgetConfig, *, create: bool = True
    ):
        self.database_path = str(database_path)
        self.config = config
        if create:
            Path(self.database_path).parent.mkdir(parents=True, exist_ok=True)
        try:
            with self._connect(initialize=create) as connection:
                if create:
                    self._initialize(connection)
                self._ledger_id = self._read_identity(connection)
        except sqlite3.Error:
            raise BudgetError("Budget ledger unavailable or not initialized") from None

    @classmethod
    def open_existing(cls, database_path: str | Path, config: BudgetConfig):
        """Open an initialized ledger without creating or migrating any tables."""
        return cls(database_path, config, create=False)

    @property
    def ledger_id(self) -> str:
        return self._ledger_id

    @staticmethod
    def _read_identity(connection) -> str:
        row = connection.execute(
            "SELECT ledger_id FROM budget_identity WHERE id = 1"
        ).fetchone()
        if row is None or not isinstance(row[0], str) or not row[0]:
            raise BudgetError("Missing budget ledger identity")
        return row[0]

    def _initialize(self, connection):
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

        connection.execute(
            "CREATE TABLE IF NOT EXISTS budget_identity ("
            "id INTEGER PRIMARY KEY CHECK(id = 1), ledger_id TEXT NOT NULL)"
        )
        connection.execute(
            "INSERT OR IGNORE INTO budget_identity VALUES (1, ?)", (str(uuid.uuid4()),)
        )
        connection.execute(
            """CREATE TABLE IF NOT EXISTS benchmark_attempts (
                plan_pin TEXT NOT NULL, case_id TEXT NOT NULL, repetition INTEGER NOT NULL,
                reservation_id TEXT NOT NULL UNIQUE REFERENCES budget_entries(reservation_id),
                PRIMARY KEY (plan_pin, case_id, repetition)
            )"""
        )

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
    def _connect(self, *, initialize=False):
        """Check the identity in the transaction used for each operation."""
        uri = Path(self.database_path).resolve().as_uri()
        mode = "rwc" if initialize else "rw"
        with closing(
            sqlite3.connect(f"{uri}?mode={mode}", timeout=30, uri=True)
        ) as connection:
            with connection:
                connection.execute("PRAGMA foreign_keys = ON")
                connection.execute("BEGIN IMMEDIATE")
                if (
                    hasattr(self, "_ledger_id")
                    and self._read_identity(connection) != self.ledger_id
                ):
                    raise BudgetError("Budget ledger identity changed")
                yield connection

    def verify_attempts(
        self, plan_pin: str, expected: dict[tuple[str, int], tuple[str, str]]
    ) -> None:
        """Require one dispatched, settled ledger item per completed run, in both directions."""
        try:
            with self._connect() as connection:
                rows = connection.execute(
                    """SELECT a.case_id, a.repetition, a.reservation_id, e.actual_pln,
                              e.status, e.dispatch_started
                       FROM benchmark_attempts a LEFT JOIN budget_entries e
                       ON a.reservation_id = e.reservation_id WHERE a.plan_pin = ?""",
                    (plan_pin,),
                ).fetchall()
        except sqlite3.Error:
            raise BudgetError("Cannot verify benchmark ledger history") from None
        if len(rows) != len(expected) or any(
            status != "settled"
            or started != 1
            or expected.get((case_id, number)) != (rid, actual)
            for case_id, number, rid, actual, status, started in rows
        ):
            raise BudgetError("Benchmark ledger history mismatch")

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

    @staticmethod
    def retained_attempts(connection):
        """Map reviewed reservations to stopped plans. Validate every stored row."""
        if not connection.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='budget_retentions'"
        ).fetchone():
            return {}
        columns = {
            row[1] for row in connection.execute("PRAGMA table_info(budget_retentions)")
        }
        repetition = "r.repetition" if "repetition" in columns else "1"
        rows = connection.execute(f"""
            SELECT r.reservation_id, r.plan_pin FROM budget_retentions r
            JOIN benchmark_attempts a USING(reservation_id)
            JOIN budget_entries b USING(reservation_id)
            WHERE a.plan_pin=r.plan_pin AND a.case_id=r.case_id AND a.repetition={repetition} AND a.repetition>=1
            AND b.status='uncertain' AND b.dispatch_started=1
            AND b.actual_pln IS NULL AND b.reserved_pln=r.retained_pln
            AND r.retained_pln='0.500280' AND length(r.decision_sha256)=64
            AND length(r.ledger_sha256)=64 AND length(r.owner_sha256)=64
        """).fetchall()
        count = connection.execute("SELECT COUNT(*) FROM budget_retentions").fetchone()[
            0
        ]
        if (
            not rows
            or len(dict(rows)) != count
            or len({pin for _, pin in rows}) != count
        ):
            raise BudgetError("Invalid retention record")
        return dict(rows)

    def _requires_reconciliation(self, connection) -> bool:
        retained = self.retained_attempts(connection)
        rows = connection.execute(
            "SELECT reserved_pln, actual_pln, status, dispatch_started, reservation_id FROM budget_entries"
        )
        return any(
            (status == "uncertain" and rid not in retained)
            or (status == "reserved" and started == 1)
            or (
                status == "settled"
                and self._validate_money(actual) > self._validate_money(reserved)
            )
            for reserved, actual, status, started, rid in rows
        )

    def availability(self) -> tuple[Decimal, bool]:
        """Balance and dispatch block from one ledger snapshot."""
        try:
            with self._connect() as connection:
                remaining = self.config.limit_pln - self._committed_total(connection)
                return remaining, self._requires_reconciliation(connection)
        except (sqlite3.Error, InvalidOperation):
            raise BudgetError("Budget ledger could not be read") from None

    def reserve(
        self,
        *,
        input_tokens: int,
        output_tokens: int | None = None,
        attempt: tuple[str, str, int] | None = None,
    ) -> BudgetReservation:
        config = self.config
        output = (
            self.config.reserve_output_tokens
            if output_tokens is None
            else output_tokens
        )
        amount = self.estimate_pln(input_tokens, output)
        reservation_id = str(uuid.uuid4())

        try:
            with self._connect() as connection:
                if self._requires_reconciliation(connection):
                    raise BudgetError("Budget ledger requires reconciliation")
                if (
                    attempt is not None
                    and attempt[0] in self.retained_attempts(connection).values()
                ):
                    raise BudgetError("Retained plan cannot resume")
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
                if attempt is not None:
                    connection.execute(
                        "INSERT INTO benchmark_attempts VALUES (?, ?, ?, ?)",
                        (*attempt, reservation_id),
                    )
                connection.commit()
        except (sqlite3.Error, InvalidOperation):
            raise BudgetError("Budget reservation could not be recorded") from None

        return BudgetReservation(reservation_id, amount, config)

    def begin_dispatch(self, reservation: BudgetReservation) -> None:
        """Persist dispatch intent before any external request."""
        try:
            with self._connect() as connection:
                if self._requires_reconciliation(connection):
                    raise BudgetError("Budget ledger requires reconciliation")

                if self._committed_total(connection) > self.config.limit_pln:
                    raise BudgetError("Project API budget limit would be exceeded")

                row = connection.execute(
                    "SELECT input_tokens, output_tokens, reserved_pln FROM budget_entries WHERE reservation_id = ?",
                    (reservation.reservation_id,),
                ).fetchone()
                if row is None:
                    raise BudgetError("Budget reservation is not active")
                if (
                    reservation.config != self.config
                    or self._validate_money(row[2]) != reservation.reserved_pln
                    or self.estimate_pln(row[0], row[1]) != reservation.reserved_pln
                ):
                    raise BudgetError("Budget reservation pricing changed")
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
        if reservation.config != self.config:
            raise BudgetError("Budget reservation pricing changed")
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
            raise BudgetOverrun(actual)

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

    def reconcile_uncertain(
        self,
        *,
        plan_pin: str,
        case_id: str,
        repetition: int,
        reservation_id: str,
        ledger_sha256: str,
        evidence_sha256: str,
        decision_sha256: str,
        actual_pln: str | None,
        retain_full: bool = False,
    ) -> None:
        """Owner-reviewed financial disposition only. Never repair a checkpoint."""
        import hashlib
        import re

        if not all(
            re.fullmatch("[0-9a-f]{64}", x)
            for x in (plan_pin, ledger_sha256, evidence_sha256, decision_sha256)
        ) or not isinstance(retain_full, bool):
            raise BudgetError("Invalid reconciliation inputs")
        if retain_full:
            if actual_pln is not None or type(repetition) is not int or repetition < 1:
                raise BudgetError("Invalid retention")
        elif not isinstance(actual_pln, str) or not re.fullmatch(
            r"(?:0|[1-9][0-9]{0,8})[.][0-9]{6}", actual_pln
        ):
            raise BudgetError("Invalid reconciliation inputs")
        with self._connect() as con:
            if (
                hashlib.sha256(Path(self.database_path).read_bytes()).hexdigest()
                != ledger_sha256
            ):
                raise BudgetError("Ledger changed")
            row = con.execute(
                """SELECT b.reserved_pln FROM budget_entries b
                JOIN benchmark_attempts a ON b.reservation_id=a.reservation_id
                WHERE a.plan_pin=? AND a.case_id=? AND a.repetition=? AND a.reservation_id=?
                AND b.status='uncertain' AND b.dispatch_started=1 AND b.actual_pln IS NULL""",
                (plan_pin, case_id, repetition, reservation_id),
            ).fetchone()
            if row is None:
                raise BudgetError("No matching uncertain attempt")
            self._committed_total(con)
            retained = self.retained_attempts(con)
            if reservation_id in retained or plan_pin in retained.values():
                raise BudgetError("Reservation already retained")
            if retain_full:
                pending = {
                    v[0]
                    for v in con.execute(
                        "SELECT reservation_id FROM budget_entries WHERE status!='settled'"
                    )
                }
                if row[0] != "0.500280" or pending - set(retained) != {reservation_id}:
                    raise BudgetError("Ambiguous development incident")
                # The original singleton schema has CHECK(id=1). Preserve its
                # entire row, including timestamp, in the same transaction.
                if not retained or "repetition" not in {
                    v[1] for v in con.execute("PRAGMA table_info(budget_retentions)")
                }:
                    if retained:
                        con.execute(
                            "ALTER TABLE budget_retentions RENAME TO budget_retentions_v1"
                        )
                    con.execute("""CREATE TABLE budget_retentions (
                        id INTEGER PRIMARY KEY,
                        reservation_id TEXT NOT NULL UNIQUE REFERENCES budget_entries(reservation_id),
                        plan_pin TEXT NOT NULL UNIQUE, case_id TEXT NOT NULL,
                        retained_pln TEXT NOT NULL CHECK(retained_pln='0.500280'),
                        ledger_sha256 TEXT NOT NULL, owner_sha256 TEXT NOT NULL,
                        decision_sha256 TEXT NOT NULL UNIQUE, recorded_utc TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                        repetition INTEGER NOT NULL CHECK(repetition>=1))""")
                    if retained:
                        con.execute(
                            "INSERT INTO budget_retentions SELECT *,1 FROM budget_retentions_v1"
                        )
                        con.execute("DROP TABLE budget_retentions_v1")
                con.execute(
                    """INSERT INTO budget_retentions
                    (reservation_id,plan_pin,case_id,retained_pln,ledger_sha256,owner_sha256,decision_sha256,repetition)
                    VALUES (?,?,?,?,?,?,?,?)""",
                    (
                        reservation_id,
                        plan_pin,
                        case_id,
                        row[0],
                        ledger_sha256,
                        evidence_sha256,
                        decision_sha256,
                        repetition,
                    ),
                )
                if self.retained_attempts(con) != {
                    **retained,
                    reservation_id: plan_pin,
                } or self._requires_reconciliation(con):
                    raise BudgetError("Retention verification failed")
                return
            con.execute("""CREATE TABLE IF NOT EXISTS budget_reconciliations (
                reservation_id TEXT PRIMARY KEY REFERENCES budget_entries(reservation_id),
                original_status TEXT NOT NULL, reserved_pln TEXT NOT NULL,
                actual_pln TEXT NOT NULL, ledger_sha256 TEXT NOT NULL,
                evidence_sha256 TEXT NOT NULL, decision_sha256 TEXT NOT NULL,
                recorded_utc TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)""")
            con.execute(
                """INSERT INTO budget_reconciliations
                (reservation_id,original_status,reserved_pln,actual_pln,ledger_sha256,evidence_sha256,decision_sha256)
                VALUES (?,'uncertain',?,?,?,?,?)""",
                (
                    reservation_id,
                    row[0],
                    actual_pln,
                    ledger_sha256,
                    evidence_sha256,
                    decision_sha256,
                ),
            )
            if (
                con.execute(
                    """UPDATE budget_entries SET actual_pln=?,status='settled'
                    WHERE reservation_id=? AND status='uncertain' AND actual_pln IS NULL AND dispatch_started=1""",
                    (actual_pln, reservation_id),
                ).rowcount
                != 1
            ):
                raise BudgetError("Concurrent change")
