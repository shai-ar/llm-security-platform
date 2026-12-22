"""Durable single-host budget reservations backed by SQLite transactions.

This reference is for a local persistent volume, not a distributed database.
"""
import sqlite3
from contextlib import closing


class BudgetError(ValueError):
    """Invalid budget, reservation, or idempotency request."""


class BudgetExceeded(BudgetError):
    """A reservation would exceed the configured request or cost cap."""


class SQLiteBudget:
    def __init__(self, path, timeout=5.0):
        if not isinstance(path, str) or not path:
            raise BudgetError("database path must be a non-empty string")
        if isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or timeout <= 0:
            raise BudgetError("timeout must be positive")
        self.path = path
        self.timeout = float(timeout)
        with closing(self._connect()) as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript("""
                CREATE TABLE IF NOT EXISTS budgets (
                    tenant_id TEXT NOT NULL,
                    budget_id TEXT NOT NULL,
                    max_requests INTEGER NOT NULL CHECK(max_requests > 0),
                    max_cost_micros INTEGER NOT NULL CHECK(max_cost_micros > 0),
                    reserved_requests INTEGER NOT NULL DEFAULT 0 CHECK(reserved_requests >= 0),
                    reserved_cost_micros INTEGER NOT NULL DEFAULT 0 CHECK(reserved_cost_micros >= 0),
                    PRIMARY KEY (tenant_id, budget_id)
                );
                CREATE TABLE IF NOT EXISTS reservations (
                    tenant_id TEXT NOT NULL,
                    budget_id TEXT NOT NULL,
                    idempotency_key TEXT NOT NULL,
                    cost_micros INTEGER NOT NULL CHECK(cost_micros > 0),
                    PRIMARY KEY (tenant_id, budget_id, idempotency_key),
                    FOREIGN KEY (tenant_id, budget_id)
                      REFERENCES budgets(tenant_id, budget_id)
                );
            """)

    def _connect(self):
        db = sqlite3.connect(self.path, timeout=self.timeout, isolation_level=None)
        db.execute("PRAGMA foreign_keys=ON")
        return db

    @staticmethod
    def _positive_int(value, name):
        if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
            raise BudgetError(f"{name} must be a positive integer")

    @staticmethod
    def _identifier(value, name):
        if not isinstance(value, str) or not value or value.strip() != value:
            raise BudgetError(f"{name} must be a non-empty, trimmed string")

    def create_budget(self, tenant_id, budget_id, max_requests, max_cost_micros):
        self._identifier(tenant_id, "tenant_id")
        self._identifier(budget_id, "budget_id")
        self._positive_int(max_requests, "max_requests")
        self._positive_int(max_cost_micros, "max_cost_micros")
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT max_requests, max_cost_micros FROM budgets WHERE tenant_id=? AND budget_id=?",
                (tenant_id, budget_id),
            ).fetchone()
            if row:
                if row != (max_requests, max_cost_micros):
                    db.rollback()
                    raise BudgetError("budget already exists with different limits")
            else:
                db.execute(
                    "INSERT INTO budgets(tenant_id,budget_id,max_requests,max_cost_micros) VALUES(?,?,?,?)",
                    (tenant_id, budget_id, max_requests, max_cost_micros),
                )
            db.commit()

    def reserve(self, tenant_id, budget_id, idempotency_key, cost_micros):
        """Reserve one request and cost atomically; identical retries are idempotent."""
        self._identifier(tenant_id, "tenant_id")
        self._identifier(budget_id, "budget_id")
        self._identifier(idempotency_key, "idempotency_key")
        self._positive_int(cost_micros, "cost_micros")
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            existing = db.execute(
                "SELECT cost_micros FROM reservations WHERE tenant_id=? AND budget_id=? AND idempotency_key=?",
                (tenant_id, budget_id, idempotency_key),
            ).fetchone()
            if existing:
                if existing[0] != cost_micros:
                    db.rollback()
                    raise BudgetError("idempotency key reused with different cost")
                db.commit()
                return False
            budget = db.execute(
                "SELECT max_requests,max_cost_micros,reserved_requests,reserved_cost_micros "
                "FROM budgets WHERE tenant_id=? AND budget_id=?",
                (tenant_id, budget_id),
            ).fetchone()
            if budget is None:
                db.rollback()
                raise BudgetError("unknown tenant budget")
            max_requests, max_cost, used_requests, used_cost = budget
            if used_requests + 1 > max_requests or used_cost + cost_micros > max_cost:
                db.rollback()
                raise BudgetExceeded("request or cost budget exhausted")
            db.execute(
                "INSERT INTO reservations(tenant_id,budget_id,idempotency_key,cost_micros) VALUES(?,?,?,?)",
                (tenant_id, budget_id, idempotency_key, cost_micros),
            )
            db.execute(
                "UPDATE budgets SET reserved_requests=reserved_requests+1, "
                "reserved_cost_micros=reserved_cost_micros+? WHERE tenant_id=? AND budget_id=?",
                (cost_micros, tenant_id, budget_id),
            )
            db.commit()
            return True

    def usage(self, tenant_id, budget_id):
        self._identifier(tenant_id, "tenant_id")
        self._identifier(budget_id, "budget_id")
        with closing(self._connect()) as db:
            row = db.execute(
                "SELECT max_requests,max_cost_micros,reserved_requests,reserved_cost_micros "
                "FROM budgets WHERE tenant_id=? AND budget_id=?", (tenant_id, budget_id)
            ).fetchone()
        if row is None:
            raise BudgetError("unknown tenant budget")
        return dict(zip(("max_requests", "max_cost_micros", "reserved_requests", "reserved_cost_micros"), row))
