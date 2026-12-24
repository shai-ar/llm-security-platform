"""Idempotent ingestion of authenticated provider usage events.

The caller must authenticate the provider event and derive tenant identity from
trusted workload context before calling this local, single-host adapter.
"""
from contextlib import closing

from sqlite_budget import BudgetError, BudgetExceeded, SQLiteBudget


class ReconciliationError(BudgetError):
    """Provider event conflicts with an existing reconciliation."""


class ProviderUsageReconciler:
    """Atomically bind one provider event to one SQLite reservation settlement."""

    def __init__(self, budget):
        if not isinstance(budget, SQLiteBudget):
            raise BudgetError("budget must be a SQLiteBudget instance")
        self.budget = budget
        with closing(budget._connect()) as db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS provider_events (
                    tenant_id TEXT NOT NULL,
                    provider TEXT NOT NULL,
                    event_id TEXT NOT NULL,
                    budget_id TEXT NOT NULL,
                    idempotency_key TEXT NOT NULL,
                    actual_cost_micros INTEGER NOT NULL CHECK(actual_cost_micros >= 0),
                    PRIMARY KEY(tenant_id, provider, event_id),
                    UNIQUE(tenant_id, budget_id, idempotency_key),
                    FOREIGN KEY(tenant_id, budget_id, idempotency_key)
                      REFERENCES reservations(tenant_id, budget_id, idempotency_key)
                )
            """)

    def record(self, tenant_id, budget_id, reservation_key, provider, event_id,
               actual_cost_micros):
        """Record once; duplicate identical events are no-ops.

        Event authentication, tenant derivation and currency conversion are
        caller responsibilities. A failed over-cap event is not persisted.
        """
        SQLiteBudget._id(tenant_id, "tenant_id")
        SQLiteBudget._id(budget_id, "budget_id")
        SQLiteBudget._id(reservation_key, "reservation_key")
        SQLiteBudget._id(provider, "provider")
        SQLiteBudget._id(event_id, "event_id")
        SQLiteBudget._amount(actual_cost_micros, "actual_cost_micros", True)

        with closing(self.budget._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            prior = db.execute(
                """SELECT budget_id, idempotency_key, actual_cost_micros
                   FROM provider_events
                   WHERE tenant_id=? AND provider=? AND event_id=?""",
                (tenant_id, provider, event_id),
            ).fetchone()
            expected = (budget_id, reservation_key, actual_cost_micros)
            if prior:
                if prior != expected:
                    db.rollback()
                    raise ReconciliationError("provider event ID conflicts with prior payload")
                db.commit()
                return False

            reservation_event = db.execute(
                """SELECT provider, event_id, actual_cost_micros
                   FROM provider_events
                   WHERE tenant_id=? AND budget_id=? AND idempotency_key=?""",
                (tenant_id, budget_id, reservation_key),
            ).fetchone()
            if reservation_event:
                db.rollback()
                raise ReconciliationError("reservation already has a provider usage event")

            reservation = db.execute(
                """SELECT cost_micros, status, actual_cost_micros
                   FROM reservations
                   WHERE tenant_id=? AND budget_id=? AND idempotency_key=?""",
                (tenant_id, budget_id, reservation_key),
            ).fetchone()
            if not reservation:
                db.rollback()
                raise BudgetError("unknown reservation")

            estimate, status, previous_actual = reservation
            if status == "released":
                db.rollback()
                raise BudgetError("released reservation cannot be reconciled")
            if status == "settled":
                if previous_actual != actual_cost_micros:
                    db.rollback()
                    raise ReconciliationError("provider usage differs from prior settlement")
            else:
                delta = actual_cost_micros - estimate
                limits = db.execute(
                    """SELECT max_cost_micros, reserved_cost_micros
                       FROM budgets WHERE tenant_id=? AND budget_id=?""",
                    (tenant_id, budget_id),
                ).fetchone()
                if delta > 0 and limits[1] + delta > limits[0]:
                    db.rollback()
                    raise BudgetExceeded("provider usage exceeds remaining budget")
                db.execute(
                    """UPDATE budgets SET reserved_cost_micros=reserved_cost_micros+?
                       WHERE tenant_id=? AND budget_id=?""",
                    (delta, tenant_id, budget_id),
                )
                db.execute(
                    """UPDATE reservations
                       SET status='settled', actual_cost_micros=?
                       WHERE tenant_id=? AND budget_id=? AND idempotency_key=?""",
                    (actual_cost_micros, tenant_id, budget_id, reservation_key),
                )

            db.execute(
                """INSERT INTO provider_events
                   (tenant_id, provider, event_id, budget_id, idempotency_key, actual_cost_micros)
                   VALUES(?,?,?,?,?,?)""",
                (tenant_id, provider, event_id, budget_id, reservation_key,
                 actual_cost_micros),
            )
            db.commit()
            return True
