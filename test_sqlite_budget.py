import os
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

    def test_persistence_after_reopen(self):
        self.budget.reserve("tenant-a", "eval-1", "persist", 7)
        reopened = SQLiteBudget(self.path)
        self.assertEqual(reopened.usage("tenant-a", "eval-1")["reserved_cost_micros"], 7)


if __name__ == "__main__":
    unittest.main()
