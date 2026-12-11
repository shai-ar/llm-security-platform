import unittest
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, Lock
from atomic_budget import AtomicBudget, execute_budgeted

class BudgetTests(unittest.TestCase):
    def setUp(self):
        self.identity = {'tenant':'a','scopes':{'records.read'},'records':{'1'}}
        self.proposal = {'tool':'records.read','tenant':'a','record':'1'}

    def test_parallel_adapter_limit(self):
        budget = AtomicBudget(3)
        barrier = Barrier(16)
        calls = []
        lock = Lock()
        def reader(*args):
            with lock:
                calls.append(args)
        def attempt(_):
            barrier.wait(timeout=10)
            try:
                execute_budgeted(self.identity, self.proposal, budget, reader)
                return True
            except PermissionError:
                return False
        with ThreadPoolExecutor(max_workers=16) as pool:
            self.assertEqual(sum(pool.map(attempt, range(16))), 3)
        self.assertEqual(calls, [('a','1')]*3)
        self.assertEqual(budget.remaining, 0)

    def test_invalid_limits(self):
        for value in (True, -1, '1', None, 1.5):
            with self.subTest(value=value), self.assertRaises(ValueError):
                AtomicBudget(value)

    def test_denial_does_not_consume(self):
        budget = AtomicBudget(1)
        with self.assertRaises(PermissionError):
            execute_budgeted(self.identity, dict(self.proposal, tenant='b'), budget, lambda *a:self.fail('called'))
        self.assertEqual(budget.remaining, 1)

    def test_failure_consumes_reservation(self):
        budget = AtomicBudget(1)
        def fail(*args):
            raise RuntimeError('synthetic adapter failure')
        with self.assertRaises(RuntimeError):
            execute_budgeted(self.identity, self.proposal, budget, fail)
        with self.assertRaises(PermissionError):
            execute_budgeted(self.identity, self.proposal, budget, lambda *a:self.fail('called'))
        self.assertEqual(budget.remaining, 0)
