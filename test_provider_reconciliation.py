import os
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor

from provider_reconciliation import ProviderUsageReconciler, ReconciliationError
from sqlite_budget import BudgetError, BudgetExceeded, SQLiteBudget


class ProviderUsageReconciliationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.budget = SQLiteBudget(os.path.join(self.temp.name, "budget.db"))
        self.budget.create_budget("tenant-a", "eval", 4, 100)
        self.reconciler = ProviderUsageReconciler(self.budget)

    def tearDown(self):
        self.temp.cleanup()

    def reserve(self, key, amount):
        self.budget.reserve("tenant-a", "eval", key, amount)

    def record(self, key, event, amount, provider="provider-x"):
        return self.reconciler.record(
            "tenant-a", "eval", key, provider, event, amount
        )

    def test_event_settles_and_identical_delivery_is_idempotent(self):
        self.reserve("request-1", 30)
        self.assertTrue(self.record("request-1", "evt-1", 24))
        self.assertFalse(self.record("request-1", "evt-1", 24))
        self.assertEqual(
            self.budget.reservation("tenant-a", "eval", "request-1")["status"],
            "settled",
        )
        self.assertEqual(
            self.budget.usage("tenant-a", "eval")["reserved_cost_micros"], 24
        )

    def test_concurrent_duplicate_delivery_settles_once(self):
        self.reserve("request-1", 30)

        def deliver(_):
            return self.record("request-1", "evt-concurrent", 24)

        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(deliver, range(8)))

        self.assertEqual(results.count(True), 1)
        self.assertEqual(results.count(False), 7)
        self.assertEqual(
            self.budget.reservation("tenant-a", "eval", "request-1")["status"],
            "settled",
        )
        self.assertEqual(
            self.budget.usage("tenant-a", "eval")["reserved_cost_micros"], 24
        )

    def test_event_id_reuse_with_changed_payload_is_rejected(self):
        self.reserve("request-1", 30)
        self.record("request-1", "evt-1", 24)
        with self.assertRaises(ReconciliationError):
            self.record("request-1", "evt-1", 25)

    def test_reservation_cannot_be_settled_by_two_provider_events(self):
        self.reserve("request-1", 30)
        self.record("request-1", "evt-1", 24)
        with self.assertRaises(ReconciliationError):
            self.record("request-1", "evt-2", 24)

    def test_over_cap_event_rolls_back_and_can_be_retried(self):
        self.reserve("request-1", 60)
        self.reserve("request-2", 40)
        with self.assertRaises(BudgetExceeded):
            self.record("request-1", "evt-1", 70)
        self.assertEqual(
            self.budget.reservation("tenant-a", "eval", "request-1")["status"],
            "reserved",
        )
        self.budget.release("tenant-a", "eval", "request-2")
        self.assertTrue(self.record("request-1", "evt-1", 70))

    def test_wrong_tenant_and_released_reservation_are_rejected(self):
        self.reserve("request-1", 10)
        self.budget.release("tenant-a", "eval", "request-1")
        with self.assertRaises(BudgetError):
            self.reconciler.record("tenant-b", "eval", "request-1",
                                   "provider-x", "evt-1", 5)
        with self.assertRaises(BudgetError):
            self.record("request-1", "evt-2", 5)

    def test_same_event_id_is_scoped_by_provider_and_tenant(self):
        self.reserve("request-1", 10)
        self.record("request-1", "evt-1", 8, provider="provider-x")
        self.reserve("request-2", 10)
        self.assertTrue(self.record("request-2", "evt-1", 7, provider="provider-y"))


if __name__ == "__main__":
    unittest.main()
