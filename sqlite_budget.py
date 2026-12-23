"""Single-host SQLite reservation ledger; not a distributed budget authority."""
import math
import sqlite3
from contextlib import closing


class BudgetError(ValueError):
    """Invalid or conflicting budget operation."""


class BudgetExceeded(BudgetError):
    """Budget capacity would be exceeded."""


class SQLiteBudget:
    MAX_SQLITE_INTEGER = (1 << 63) - 1

    def __init__(self, path, timeout=5.0):
        if not isinstance(path, str) or not path or "\x00" in path:
            raise BudgetError("database path must be a non-empty path without NUL")
        if (isinstance(timeout, bool) or not isinstance(timeout, (int, float))
                or not math.isfinite(timeout) or timeout <= 0):
            raise BudgetError("timeout must be finite and positive")
        self.path, self.timeout = path, float(timeout)
        with closing(self._connect()) as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript("""
                CREATE TABLE IF NOT EXISTS budgets (
                  tenant_id TEXT NOT NULL, budget_id TEXT NOT NULL,
                  max_requests INTEGER NOT NULL CHECK(max_requests>0),
                  max_cost_micros INTEGER NOT NULL CHECK(max_cost_micros>0),
                  reserved_requests INTEGER NOT NULL DEFAULT 0 CHECK(reserved_requests>=0),
                  reserved_cost_micros INTEGER NOT NULL DEFAULT 0 CHECK(reserved_cost_micros>=0),
                  PRIMARY KEY(tenant_id,budget_id));
                CREATE TABLE IF NOT EXISTS reservations (
                  tenant_id TEXT NOT NULL, budget_id TEXT NOT NULL, idempotency_key TEXT NOT NULL,
                  cost_micros INTEGER NOT NULL CHECK(cost_micros>0),
                  status TEXT NOT NULL DEFAULT 'reserved'
                    CHECK(status IN ('reserved','settled','released')),
                  actual_cost_micros INTEGER CHECK(actual_cost_micros IS NULL OR actual_cost_micros>=0),
                  PRIMARY KEY(tenant_id,budget_id,idempotency_key),
                  FOREIGN KEY(tenant_id,budget_id) REFERENCES budgets(tenant_id,budget_id));
            """)
            # Upgrade databases created by the reservation-only reference.
            columns = {row[1] for row in db.execute("PRAGMA table_info(reservations)")}
            if "status" not in columns:
                db.execute("ALTER TABLE reservations ADD COLUMN status TEXT NOT NULL DEFAULT 'reserved' CHECK(status IN ('reserved','settled','released'))")
            if "actual_cost_micros" not in columns:
                db.execute("ALTER TABLE reservations ADD COLUMN actual_cost_micros INTEGER CHECK(actual_cost_micros IS NULL OR actual_cost_micros >= 0)")

    def _connect(self):
        db = sqlite3.connect(self.path, timeout=self.timeout, isolation_level=None)
        db.execute("PRAGMA foreign_keys=ON")
        return db

    @staticmethod
    def _id(value, name):
        if not isinstance(value, str) or not value or value.strip() != value:
            raise BudgetError(f"{name} must be a non-empty, trimmed string")

    @staticmethod
    def _amount(value, name, allow_zero=False):
        if (isinstance(value, bool) or not isinstance(value, int)
                or value < (0 if allow_zero else 1)
                or value > SQLiteBudget.MAX_SQLITE_INTEGER):
            raise BudgetError(f"{name} must be a SQLite-safe integer")

    def create_budget(self, tenant_id, budget_id, max_requests, max_cost_micros):
        self._id(tenant_id, "tenant_id"); self._id(budget_id, "budget_id")
        self._amount(max_requests, "max_requests"); self._amount(max_cost_micros, "max_cost_micros")
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT max_requests,max_cost_micros FROM budgets WHERE tenant_id=? AND budget_id=?",
                             (tenant_id,budget_id)).fetchone()
            if row and row != (max_requests,max_cost_micros):
                db.rollback(); raise BudgetError("budget already exists with different limits")
            if not row:
                db.execute("INSERT INTO budgets(tenant_id,budget_id,max_requests,max_cost_micros) VALUES(?,?,?,?)",
                           (tenant_id,budget_id,max_requests,max_cost_micros))
            db.commit()

    def reserve(self, tenant_id, budget_id, idempotency_key, cost_micros):
        self._id(tenant_id,"tenant_id"); self._id(budget_id,"budget_id"); self._id(idempotency_key,"idempotency_key")
        self._amount(cost_micros,"cost_micros")
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            old = db.execute("SELECT cost_micros,status FROM reservations WHERE tenant_id=? AND budget_id=? AND idempotency_key=?",
                             (tenant_id,budget_id,idempotency_key)).fetchone()
            if old:
                if old[0] != cost_micros or old[1] == "released":
                    db.rollback(); raise BudgetError("idempotency key conflicts with prior reservation")
                db.commit(); return False
            b = db.execute("SELECT max_requests,max_cost_micros,reserved_requests,reserved_cost_micros FROM budgets WHERE tenant_id=? AND budget_id=?",
                           (tenant_id,budget_id)).fetchone()
            if not b:
                db.rollback(); raise BudgetError("unknown tenant budget")
            if b[2]+1>b[0] or b[3]+cost_micros>b[1]:
                db.rollback(); raise BudgetExceeded("request or cost budget exhausted")
            db.execute("INSERT INTO reservations(tenant_id,budget_id,idempotency_key,cost_micros) VALUES(?,?,?,?)",
                       (tenant_id,budget_id,idempotency_key,cost_micros))
            db.execute("UPDATE budgets SET reserved_requests=reserved_requests+1,reserved_cost_micros=reserved_cost_micros+? WHERE tenant_id=? AND budget_id=?",
                       (cost_micros,tenant_id,budget_id))
            db.commit(); return True

    def settle(self, tenant_id, budget_id, idempotency_key, actual_cost_micros):
        """Settle once; identical retries are no-ops. Over-cap settlement remains reserved."""
        self._id(tenant_id,"tenant_id"); self._id(budget_id,"budget_id"); self._id(idempotency_key,"idempotency_key")
        self._amount(actual_cost_micros,"actual_cost_micros",True)
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            row=db.execute("SELECT cost_micros,status,actual_cost_micros FROM reservations WHERE tenant_id=? AND budget_id=? AND idempotency_key=?",
                           (tenant_id,budget_id,idempotency_key)).fetchone()
            if not row:
                db.rollback(); raise BudgetError("unknown reservation")
            estimate,status,previous=row
            if status=="settled":
                if previous != actual_cost_micros:
                    db.rollback(); raise BudgetError("reservation settled with different actual cost")
                db.commit(); return False
            if status!="reserved":
                db.rollback(); raise BudgetError("released reservation cannot be settled")
            delta=actual_cost_micros-estimate
            b=db.execute("SELECT max_cost_micros,reserved_cost_micros FROM budgets WHERE tenant_id=? AND budget_id=?",
                         (tenant_id,budget_id)).fetchone()
            if delta>0 and b[1]+delta>b[0]:
                db.rollback(); raise BudgetExceeded("actual cost exceeds remaining budget")
            db.execute("UPDATE budgets SET reserved_cost_micros=reserved_cost_micros+? WHERE tenant_id=? AND budget_id=?",
                       (delta,tenant_id,budget_id))
            db.execute("UPDATE reservations SET status='settled',actual_cost_micros=? WHERE tenant_id=? AND budget_id=? AND idempotency_key=?",
                       (actual_cost_micros,tenant_id,budget_id,idempotency_key))
            db.commit(); return True

    def release(self, tenant_id, budget_id, idempotency_key):
        """Release an unused reservation once; settled reservations cannot be released."""
        self._id(tenant_id,"tenant_id"); self._id(budget_id,"budget_id"); self._id(idempotency_key,"idempotency_key")
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            row=db.execute("SELECT cost_micros,status FROM reservations WHERE tenant_id=? AND budget_id=? AND idempotency_key=?",
                           (tenant_id,budget_id,idempotency_key)).fetchone()
            if not row:
                db.rollback(); raise BudgetError("unknown reservation")
            cost,status=row
            if status=="released":
                db.commit(); return False
            if status!="reserved":
                db.rollback(); raise BudgetError("settled reservation cannot be released")
            db.execute("UPDATE budgets SET reserved_requests=reserved_requests-1,reserved_cost_micros=reserved_cost_micros-? WHERE tenant_id=? AND budget_id=?",
                       (cost,tenant_id,budget_id))
            db.execute("UPDATE reservations SET status='released' WHERE tenant_id=? AND budget_id=? AND idempotency_key=?",
                       (tenant_id,budget_id,idempotency_key))
            db.commit(); return True

    def reservation(self, tenant_id, budget_id, idempotency_key):
        self._id(tenant_id,"tenant_id"); self._id(budget_id,"budget_id"); self._id(idempotency_key,"idempotency_key")
        with closing(self._connect()) as db:
            row=db.execute("SELECT cost_micros,status,actual_cost_micros FROM reservations WHERE tenant_id=? AND budget_id=? AND idempotency_key=?",
                           (tenant_id,budget_id,idempotency_key)).fetchone()
        if not row: raise BudgetError("unknown reservation")
        return dict(zip(("cost_micros","status","actual_cost_micros"),row))

    def usage(self, tenant_id, budget_id):
        self._id(tenant_id,"tenant_id"); self._id(budget_id,"budget_id")
        with closing(self._connect()) as db:
            row=db.execute("SELECT max_requests,max_cost_micros,reserved_requests,reserved_cost_micros FROM budgets WHERE tenant_id=? AND budget_id=?",
                           (tenant_id,budget_id)).fetchone()
        if not row: raise BudgetError("unknown tenant budget")
        return dict(zip(("max_requests","max_cost_micros","reserved_requests","reserved_cost_micros"),row))
