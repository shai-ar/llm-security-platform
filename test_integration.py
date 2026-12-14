import unittest
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, Lock
from unittest.mock import Mock
from atomic_budget import AtomicBudget, execute_budgeted

class IntegrationTests(unittest.TestCase):
    def setUp(self):
        self.identity = dict(tenant='a', scopes=['records.read'], records=['1'])
        self.proposal = dict(tool='records.read', tenant='a', record='1')

    def test_denial_preserves_capacity(self):
        budget = AtomicBudget(1)
        reader = Mock(return_value='synthetic')
        for identity in (None, {}, dict(self.identity, scopes='records.read'),
                         dict(self.identity, records='1'), dict(self.identity, tenant='b')):
            with self.subTest(identity=identity):
                with self.assertRaises(PermissionError):
                    execute_budgeted(identity, self.proposal, budget, reader)
                self.assertEqual(budget.remaining, 1)
                reader.assert_not_called()
        self.assertEqual(execute_budgeted(self.identity, self.proposal, budget, reader), 'synthetic')
        self.assertEqual(budget.remaining, 0)
        reader.assert_called_once_with('a', '1')

    def test_parallel_limit(self):
        budget = AtomicBudget(3)
        barrier = Barrier(12)
        lock = Lock()
        calls = []
        def reader(*args):
            with lock:
                calls.append(args)
        def attempt(i):
            barrier.wait(timeout=10)
            identity = self.identity if i % 2 == 0 else dict(self.identity, records='1')
            try:
                execute_budgeted(identity, self.proposal, budget, reader)
                return i
            except PermissionError:
                return None
        with ThreadPoolExecutor(max_workers=12) as pool:
            successes = [i for i in pool.map(attempt, range(12)) if i is not None]
        self.assertEqual(len(successes), 3)
        self.assertTrue(all(i % 2 == 0 for i in successes))
        self.assertEqual(calls, [('a', '1')] * 3)
        self.assertEqual(budget.remaining, 0)

    def test_failure_consumes_reservation(self):
        budget = AtomicBudget(1)
        reader = Mock(side_effect=RuntimeError('synthetic failure'))
        with self.assertRaises(RuntimeError):
            execute_budgeted(self.identity, self.proposal, budget, reader)
        self.assertEqual(budget.remaining, 0)
        with self.assertRaises(PermissionError):
            execute_budgeted(self.identity, self.proposal, budget, reader)
        reader.assert_called_once_with('a', '1')
