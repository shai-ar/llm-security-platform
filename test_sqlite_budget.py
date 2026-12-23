import os
import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor

from sqlite_budget import BudgetError, BudgetExceeded, SQLiteBudget


class SQLiteBudgetTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.temp.name, "budget.db")
        self.budget = SQLiteBudget(self.path)
        self.budget.create_budget("tenant-a", "eval-1", 3, 100)

    def tearDown(self):
        self.temp.cleanup()

    def test_atomic_concurrent_reservations_across_connections(self):
        def reserve(i):
            try:
                return SQLiteBudget(self.path).reserve("tenant-a", "eval-1", f"req-{i}", 10)
            except BudgetExceeded:
                return False
        with ThreadPoolExecutor(max_workers=12) as pool:
            results = list(pool.map(reserve, range(12)))
        self.assertEqual(sum(results), 3)
        self.assertEqual(self.budget.usage("tenant-a", "eval-1")["reserved_cost_micros"], 30)

    def test_idempotent_retry_does_not_double_charge(self):
        self.assertTrue(self.budget.reserve("tenant-a", "eval-1", "same", 20))
        self.assertFalse(self.budget.reserve("tenant-a", "eval-1", "same", 20))
        self.assertEqual(self.budget.usage("tenant-a", "eval-1")["reserved_requests"], 1)

    def test_idempotency_key_cannot_change_cost(self):
        self.budget.reserve("tenant-a", "eval-1", "same", 20)
        with self.assertRaises(BudgetError):
            self.budget.reserve("tenant-a", "eval-1", "same", 21)

    def test_cost_limit_is_enforced_atomically(self):
        self.budget.reserve("tenant-a", "eval-1", "one", 80)
        with self.assertRaises(BudgetExceeded):
            self.budget.reserve("tenant-a", "eval-1", "two", 30)

    def test_request_limit_is_enforced(self):
        for key in ("one", "two", "three"):
            self.budget.reserve("tenant-a", "eval-1", key, 1)
        with self.assertRaises(BudgetExceeded):
            self.budget.reserve("tenant-a", "eval-1", "four", 1)

    def test_tenant_isolation_and_unknown_budget(self):
        with self.assertRaises(BudgetError):
            self.budget.reserve("tenant-b", "eval-1", "one", 1)

    def test_budget_definition_is_immutable(self):
        with self.assertRaises(BudgetError):
            self.budget.create_budget("tenant-a", "eval-1", 99, 999)

    def test_rejects_boolean_and_nonpositive_amounts(self):
        for value in (True, 0, -1, 1.5, "1"):
            with self.subTest(value=value), self.assertRaises(BudgetError):
                self.budget.reserve("tenant-a", "eval-1", "bad" + str(value), value)

    def test_rejects_sqlite_integer_overflow(self):
        too_large = SQLiteBudget.MAX_SQLITE_INTEGER + 1
        for operation in (
            lambda: self.budget.create_budget("tenant-b", "huge", too_large, 1),
            lambda: self.budget.create_budget("tenant-b", "huge-cost", 1, too_large),
            lambda: self.budget.reserve("tenant-a", "eval-1", "huge", too_large),
            lambda: self.budget.settle("tenant-a", "eval-1", "missing", too_large),
        ):
            with self.subTest(operation=operation), self.assertRaises(BudgetError):
                operation()

    def test_rejects_non_finite_timeout_and_nul_path(self):
        for timeout in (float("nan"), float("inf"), float("-inf")):
            with self.subTest(timeout=timeout), self.assertRaises(BudgetError):
                SQLiteBudget(self.path, timeout=timeout)
        with self.assertRaises(BudgetError):
            SQLiteBudget("bad\\x00path")

    def test_persistence_after_reopen(self):
        self.budget.reserve("tenant-a", "eval-1", "persist", 7)
        reopened = SQLiteBudget(self.path)
        self.assertEqual(reopened.usage("tenant-a", "eval-1")["reserved_cost_micros"], 7)

    def test_settlement_adjusts_estimate_and_is_idempotent(self):
        self.budget.reserve("tenant-a", "eval-1", "settle", 20)
        self.assertTrue(self.budget.settle("tenant-a", "eval-1", "settle", 12))
        self.assertFalse(self.budget.settle("tenant-a", "eval-1", "settle", 12))
        self.assertEqual(self.budget.reservation("tenant-a", "eval-1", "settle")["status"], "settled")
        self.assertEqual(self.budget.usage("tenant-a", "eval-1")["reserved_cost_micros"], 12)
        with self.assertRaises(BudgetError):
            self.budget.settle("tenant-a", "eval-1", "settle", 13)

    def test_over_cap_settlement_rolls_back_and_can_be_reconciled(self):
        self.budget.reserve("tenant-a", "eval-1", "over", 20)
        self.budget.reserve("tenant-a", "eval-1", "other", 75)
        with self.assertRaises(BudgetExceeded):
            self.budget.settle("tenant-a", "eval-1", "over", 30)
        self.assertEqual(self.budget.reservation("tenant-a", "eval-1", "over")["status"], "reserved")
        self.budget.release("tenant-a", "eval-1", "other")
        self.assertTrue(self.budget.settle("tenant-a", "eval-1", "over", 30))

    def test_release_refunds_once_and_cannot_be_reused(self):
        self.budget.reserve("tenant-a", "eval-1", "cancel", 40)
        self.assertTrue(self.budget.release("tenant-a", "eval-1", "cancel"))
        self.assertFalse(self.budget.release("tenant-a", "eval-1", "cancel"))
        self.assertEqual(self.budget.usage("tenant-a", "eval-1")["reserved_requests"], 0)
        with self.assertRaises(BudgetError):
            self.budget.reserve("tenant-a", "eval-1", "cancel", 40)

    def test_settled_reservation_cannot_be_released(self):
        self.budget.reserve("tenant-a", "eval-1", "done", 10)
        self.budget.settle("tenant-a", "eval-1", "done", 8)
        with self.assertRaises(BudgetError):
            self.budget.release("tenant-a", "eval-1", "done")

    def test_unknown_reservation_and_invalid_settlement_rejected(self):
        with self.assertRaises(BudgetError):
            self.budget.settle("tenant-a", "eval-1", "missing", 0)
        self.budget.reserve("tenant-a", "eval-1", "bad", 10)
        for value in (True, -1, 1.5, "1"):
            with self.subTest(value=value), self.assertRaises(BudgetError):
                self.budget.settle("tenant-a", "eval-1", "bad", value)

    def test_existing_reservation_schema_is_migrated(self):
        legacy = os.path.join(self.temp.name, "legacy.db")
        db = sqlite3.connect(legacy)
        db.executescript("""
            CREATE TABLE budgets (
              tenant_id TEXT NOT NULL, budget_id TEXT NOT NULL,
              max_requests INTEGER NOT NULL, max_cost_micros INTEGER NOT NULL,
              reserved_requests INTEGER NOT NULL DEFAULT 0,
              reserved_cost_micros INTEGER NOT NULL DEFAULT 0,
              PRIMARY KEY(tenant_id,budget_id));
            CREATE TABLE reservations (
              tenant_id TEXT NOT NULL, budget_id TEXT NOT NULL,
              idempotency_key TEXT NOT NULL, cost_micros INTEGER NOT NULL,
              PRIMARY KEY(tenant_id,budget_id,idempotency_key));
            INSERT INTO budgets VALUES('tenant-a','eval-legacy',2,100,1,20);
            INSERT INTO reservations VALUES('tenant-a','eval-legacy','prior',20);
        """)
        db.commit()
        db.close()
        upgraded = SQLiteBudget(legacy)
        self.assertEqual(upgraded.reservation("tenant-a", "eval-legacy", "prior")["status"], "reserved")
        self.assertTrue(upgraded.settle("tenant-a", "eval-legacy", "prior", 15))
        self.assertEqual(upgraded.usage("tenant-a", "eval-legacy")["reserved_cost_micros"], 15)


if __name__ == "__main__":
    unittest.main()
