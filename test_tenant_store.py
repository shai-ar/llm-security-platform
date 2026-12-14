import sqlite3
import unittest
from tenant_store import initialize, read_record, seed_batch
from atomic_budget import AtomicBudget, execute_budgeted

class StoreTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        initialize(self.db)
        seed_batch(self.db, [('a','1','alpha'),('b','1','beta'),('b','2','private')])
        self.identity = dict(tenant='a', scopes=('records.read',), records=('1','2',"' OR 1=1 --"))
        self.budget = AtomicBudget(5)
    def read(self, request):
        return read_record(self.db,self.identity,request,self.budget,execute_budgeted)
    def test_tenant_isolation(self):
        self.assertEqual(self.read({'record':'1'}),'alpha')
        self.assertIsNone(self.read({'record':'2'}))
    def test_parameter_binding(self):
        self.assertIsNone(self.read({'record':"' OR 1=1 --"}))
    def test_request_contract(self):
        for request in (None, {}, {'record':1}, {'record':'1','tenant':'b'}, {'record':''}):
            with self.assertRaises(ValueError): self.read(request)
        self.assertEqual(self.budget.remaining,5)
    def test_unauthorized(self):
        with self.assertRaises(PermissionError): self.read({'record':'3'})
        self.assertEqual(self.budget.remaining,5)
    def test_rollback(self):
        with self.assertRaises(sqlite3.IntegrityError):
            seed_batch(self.db,[('a','new','new'),('a','1','duplicate')])
        self.assertIsNone(self.db.execute('SELECT body FROM records WHERE id=?',('new',)).fetchone())
    def test_nested_transaction(self):
        self.db.execute('BEGIN')
        with self.assertRaises(RuntimeError): seed_batch(self.db,[])
        self.assertTrue(self.db.in_transaction)
