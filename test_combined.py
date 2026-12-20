import sqlite3
import unittest
from atomic_budget import AtomicBudget
from snapshot import execute_snapshot
from tenant_store import initialize, read_record, seed_batch

class CombinedTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        initialize(self.db)
        seed_batch(self.db, [('a','1','alpha'),('b','1','beta'),('b','2','private')])
        self.identity = dict(tenant='a', scopes=['records.read'], records=['1','2'])
        self.budget = AtomicBudget(1)

    def read(self, record):
        return read_record(self.db, self.identity, {'record':record}, self.budget, execute_snapshot)

    def test_mutation_after_capture(self):
        reserve = self.budget.reserve
        def mutate():
            self.identity['tenant'] = 'b'
            self.identity['records'].clear()
            return reserve()
        self.budget.reserve = mutate
        self.assertEqual(self.read('1'), 'alpha')
        self.assertEqual(self.budget.remaining, 0)

    def test_isolation_and_exhaustion(self):
        self.assertIsNone(self.read('2'))
        with self.assertRaises(PermissionError):
            self.read('1')

    def test_denial_preserves_capacity(self):
        with self.assertRaises(PermissionError):
            self.read('3')
        self.assertEqual(self.budget.remaining, 1)
        self.assertEqual(self.read('1'), 'alpha')
