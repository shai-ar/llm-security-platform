import unittest

from profile_validator import ProfileError, validate_profile


def valid_profile():
    return {
        "apiVersion": "platform.example/v1alpha1",
        "kind": "EvaluationProfile",
        "metadata": {"name": "private-eval"},
        "spec": {
            "model": {"provider": "adapter", "modelId": "approved-model", "version": "rev-2026-12-01"},
            "evaluation": {
                "mode": "offline", "dataset": "synthetic-defensive-v1",
                "sampling": {"temperature": 0, "seed": 42},
                "limits": {"maxRequests": 100, "maxInputTokens": 200000,
                           "maxOutputTokens": 50000, "maxCost": "10.00",
                           "currency": "USD", "maxConcurrency": 2, "timeoutSeconds": 30}
            },
            "tenant": {"identitySource": "workload-identity", "dataClassification": "synthetic"},
            "network": {"egressMode": "deny-by-default", "destinations": []},
            "dataHandling": {"retainPrompts": False, "redactTelemetry": True},
            "enforcement": {"requirePinnedModel": True, "requireBudgetReservation": True, "failClosed": True}
        }
    }


class ProfileValidationTests(unittest.TestCase):
    def test_valid_offline_profile(self):
        self.assertEqual(validate_profile(valid_profile()), valid_profile())

    def test_rejects_missing_model_version(self):
        p = valid_profile()
        del p["spec"]["model"]["version"]
        with self.assertRaises(ProfileError):
            validate_profile(p)

    def test_rejects_floating_model_version(self):
        p = valid_profile()
        p["spec"]["model"]["version"] = "latest"
        with self.assertRaises(ProfileError):
            validate_profile(p)

    def test_rejects_boolean_as_numeric_limit(self):
        p = valid_profile()
        p["spec"]["evaluation"]["limits"]["maxRequests"] = True
        with self.assertRaises(ProfileError):
            validate_profile(p)

    def test_rejects_negative_or_malformed_budget(self):
        for amount in ("-1", "NaN", "1e9", "01.00", "1.1234567"):
            with self.subTest(amount=amount):
                p = valid_profile()
                p["spec"]["evaluation"]["limits"]["maxCost"] = amount
                with self.assertRaises(ProfileError):
                    validate_profile(p)

    def test_rejects_non_fail_closed_policy(self):
        p = valid_profile()
        p["spec"]["enforcement"]["failClosed"] = False
        with self.assertRaises(ProfileError):
            validate_profile(p)

    def test_rejects_unknown_destination_without_trusted_allowlist(self):
        p = valid_profile()
        p["spec"]["network"] = {"egressMode": "allowlist", "destinations": ["model-api"]}
        with self.assertRaises(ProfileError):
            validate_profile(p)

    def test_accepts_only_runtime_approved_destinations(self):
        p = valid_profile()
        p["spec"]["network"] = {"egressMode": "allowlist", "destinations": ["model-api"]}
        self.assertEqual(validate_profile(p, {"model-api"}), p)
        with self.assertRaises(ProfileError):
            validate_profile(p, {"other-api"})

    def test_rejects_duplicate_destinations(self):
        p = valid_profile()
        p["spec"]["network"] = {"egressMode": "allowlist", "destinations": ["model-api", "model-api"]}
        with self.assertRaises(ProfileError):
            validate_profile(p, {"model-api"})

    def test_rejects_unknown_fields(self):
        p = valid_profile()
        p["spec"]["unexpected"] = "permissive"
        with self.assertRaises(ProfileError):
            validate_profile(p)

    def test_rejects_prompt_retention_without_redaction(self):
        p = valid_profile()
        p["spec"]["dataHandling"] = {"retainPrompts": True, "redactTelemetry": False}
        with self.assertRaises(ProfileError):
            validate_profile(p)

    def test_rejects_zero_cost_budget(self):
        p = valid_profile()
        p["spec"]["evaluation"]["limits"]["maxCost"] = "0"
        with self.assertRaises(ProfileError):
            validate_profile(p)

    def test_rejects_nonfinite_sampling(self):
        p = valid_profile()
        p["spec"]["evaluation"]["sampling"]["temperature"] = float("nan")
        with self.assertRaises(ProfileError):
            validate_profile(p)


if __name__ == "__main__":
    unittest.main()
