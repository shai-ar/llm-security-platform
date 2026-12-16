import unittest
from atomic_budget import AtomicBudget
from snapshot import execute_snapshot

class SnapshotTests(unittest.TestCase):
    def setUp(self):
        self.identity = {'tenant':'a','scopes':['records.read'],'records':['r']}
        self.request = {'tenant':'a','tool':'records.read','record':'r'}
        self.budget = AtomicBudget(1)
    def run_call(self, reader=lambda *args: args):
        return execute_snapshot(self.identity,self.request,self.budget,reader)
    def test_mutation(self):
        reserve = self.budget.reserve
        def mutate():
            self.identity['tenant']='b'
            self.identity['records'].clear()
            self.request['record']='other'
            return reserve()
        self.budget.reserve=mutate
        self.assertEqual(self.run_call(),('a','r'))
    def test_denial(self):
        self.request['tenant']='b'
        with self.assertRaises(PermissionError): self.run_call()
        self.assertEqual(self.budget.remaining,1)
    def test_malformed(self):
        self.identity['records']=[[]]
        with self.assertRaises(PermissionError): self.run_call()
        self.assertEqual(self.budget.remaining,1)
    def test_exhaustion(self):
        self.run_call()
        with self.assertRaises(PermissionError): self.run_call()
    def test_failure(self):
        def fail(*args): raise RuntimeError('synthetic failure')
        with self.assertRaises(RuntimeError): self.run_call(fail)
        self.assertEqual(self.budget.remaining,0)
