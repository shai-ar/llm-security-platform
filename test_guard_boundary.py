"""AI-assisted synthetic regression cases for the existing read-only guard."""
import unittest
from unittest.mock import Mock

from guard import execute, permit


class BoundaryTests(unittest.TestCase):
    def setUp(self):
        self.identity = {"tenant": "a", "scopes": {"records.read"}, "records": {"1"}}
        self.proposal = {"tool": "records.read", "tenant": "a", "record": "1"}

    def denied(self, identity, proposal, budget):
        reader = Mock()
        self.assertFalse(permit(identity, proposal, budget))
        with self.assertRaises(PermissionError):
            execute(identity, proposal, budget, reader)
        reader.assert_not_called()

    def test_missing_scope(self):
        self.denied(dict(self.identity, scopes=set()), self.proposal, 1)

    def test_empty_trusted_tenant(self):
        self.denied(dict(self.identity, tenant=""), dict(self.proposal, tenant=""), 1)

    def test_malformed_proposals(self):
        for proposal in (None, [], {}, dict(self.proposal, record=1),
                         dict(self.proposal, record=["1"]),
                         dict(self.proposal, approval=True)):
            with self.subTest(proposal=proposal):
                self.denied(self.identity, proposal, 1)

    def test_invalid_budget_types(self):
        for budget in (True, False, 1.0, "1", None, -1):
            with self.subTest(budget=budget):
                self.denied(self.identity, self.proposal, budget)

    def test_budget_exhaustion(self):
        reader = Mock(return_value="synthetic record")
        value, remaining = execute(self.identity, self.proposal, 1, reader)
        self.assertEqual(value, "synthetic record")
        self.assertEqual(remaining, 0)
        with self.assertRaises(PermissionError):
            execute(self.identity, self.proposal, remaining, reader)
        reader.assert_called_once_with("a", "1")
