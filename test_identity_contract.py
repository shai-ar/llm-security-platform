import unittest
from unittest.mock import Mock
from guard import execute, permit


class IdentityContractTests(unittest.TestCase):
    def setUp(self):
        self.identity = {"tenant": "demo", "scopes": ["records.read"], "records": ["r1"]}
        self.proposal = {"tool": "records.read", "tenant": "demo", "record": "r1"}

    def test_malformed_identity_denied_without_side_effects(self):
        cases = [None, [], {}, {"tenant": "demo"},
                 dict(self.identity, tenant=1), dict(self.identity, tenant=" "),
                 dict(self.identity, scopes="records.read"),
                 dict(self.identity, records="r10"),
                 dict(self.identity, scopes=None), dict(self.identity, records=None),
                 dict(self.identity, scopes={"records.read": True}),
                 dict(self.identity, records=["r1", 1])]
        for identity in cases:
            with self.subTest(identity=identity):
                reader = Mock()
                self.assertFalse(permit(identity, self.proposal, 1))
                with self.assertRaises(PermissionError):
                    execute(identity, self.proposal, 1, reader)
                reader.assert_not_called()

    def test_valid_collections(self):
        for collection in (list, tuple, set, frozenset):
            with self.subTest(collection=collection):
                identity = dict(self.identity, scopes=collection(["records.read"]),
                                records=collection(["r1"]))
                reader = Mock(return_value="synthetic")
                self.assertEqual(execute(identity, self.proposal, 1, reader), ("synthetic", 0))
                reader.assert_called_once_with("demo", "r1")

    def test_invalid_budget_and_tenant(self):
        for budget in (False, 0, -1, "1"):
            self.assertFalse(permit(self.identity, self.proposal, budget))
        self.assertFalse(permit(self.identity, dict(self.proposal, tenant="other"), 1))
