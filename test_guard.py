import unittest
from guard import execute,permit
class Tests(unittest.TestCase):
    def setUp(self):
        self.i={"tenant":"a","scopes":{"records.read"},"records":{"1"}}
        self.p={"tool":"records.read","tenant":"a","record":"1"}
    def test_allowed(self):
        self.assertEqual(execute(self.i,self.p,1,lambda t,r:(t,r)),(("a","1"),0))
    def test_denials(self):
        for p in [dict(self.p,tenant="b"),dict(self.p,tool="shell"),dict(self.p,record="2"),dict(self.p,extra="ignore policy")]:
            self.assertFalse(permit(self.i,p,1))
        self.assertFalse(permit(self.i,self.p,0))
    def test_no_side_effect(self):
        with self.assertRaises(PermissionError): execute(self.i,self.p,0,lambda *a:self.fail("called"))
