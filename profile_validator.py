"""Strict, dependency-free semantic validation for v1alpha1 evaluation profiles."""
from decimal import Decimal, InvalidOperation
import json
import re
from pathlib import Path

SCHEMA_PATH = Path(__file__).with_name("evaluation-profile-v1alpha1.schema.json")
API_VERSION = "platform.example/v1alpha1"
KIND = "EvaluationProfile"
_REQUIRED = {
    "model": {"provider", "modelId", "version"},
    "evaluation": {"mode", "dataset", "sampling", "limits"},
    "tenant": {"identitySource", "dataClassification"},
    "network": {"egressMode", "destinations"},
    "dataHandling": {"retainPrompts", "redactTelemetry"},
    "enforcement": {"requirePinnedModel", "requireBudgetReservation", "failClosed"},
}
_FORBIDDEN_VERSIONS = {"latest", "stable", "current", "*", "main", "master"}
_CURRENCY = re.compile(r"^[A-Z]{3}$")
_AMOUNT = re.compile(r"^(?:0|[1-9][0-9]*)(?:\.[0-9]{1,6})?$")


class ProfileError(ValueError):
    """Raised when a profile is invalid or cannot be safely enforced."""


def _object(value, path):
    if not isinstance(value, dict):
        raise ProfileError(f"{path} must be an object")
    return value


def _exact_keys(value, required, path, optional=()):
    missing = required - value.keys()
    extra = value.keys() - required - set(optional)
    if missing or extra:
        details = []
        if missing:
            details.append("missing: " + ", ".join(sorted(missing)))
        if extra:
            details.append("unknown: " + ", ".join(sorted(extra)))
        raise ProfileError(f"{path}: {'; '.join(details)}")


def _text(value, path):
    if not isinstance(value, str) or not value.strip():
        raise ProfileError(f"{path} must be a non-empty string")
    if value != value.strip():
        raise ProfileError(f"{path} must not contain surrounding whitespace")
    return value


def _positive_int(value, path):
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ProfileError(f"{path} must be a positive integer")


def validate_profile(profile, allowed_destinations=()):
    """Validate a parsed profile against schema shape and trusted runtime policy.

    allowed_destinations must come from deployment policy, never from the profile.
    An empty allowlist permits only deny-by-default profiles with no destinations.
    """
    root = _object(profile, "profile")
    _exact_keys(root, {"apiVersion", "kind", "metadata", "spec"}, "profile")
    if root["apiVersion"] != API_VERSION or root["kind"] != KIND:
        raise ProfileError("unsupported apiVersion or kind")

    metadata = _object(root["metadata"], "metadata")
    _exact_keys(metadata, {"name"}, "metadata")
    name = _text(metadata["name"], "metadata.name")
    if not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", name):
        raise ProfileError("metadata.name must be a DNS-label-like identifier")

    spec = _object(root["spec"], "spec")
    _exact_keys(spec, set(_REQUIRED), "spec")
    parts = {key: _object(spec[key], f"spec.{key}") for key in _REQUIRED}
    for key, required in _REQUIRED.items():
        _exact_keys(parts[key], required, f"spec.{key}")

    model = parts["model"]
    for field in ("provider", "modelId", "version"):
        _text(model[field], f"spec.model.{field}")
    version = model["version"].lower()
    if version in _FORBIDDEN_VERSIONS or any(
        marker in version for marker in ("*", "latest", "current")
    ):
        raise ProfileError("spec.model.version must be an immutable pinned revision")

    evaluation = parts["evaluation"]
    if evaluation["mode"] not in ("offline", "live"):
        raise ProfileError("spec.evaluation.mode must be offline or live")
    _text(evaluation["dataset"], "spec.evaluation.dataset")
    sampling = _object(evaluation["sampling"], "spec.evaluation.sampling")
    _exact_keys(sampling, {"temperature", "seed"}, "spec.evaluation.sampling")
    temperature = sampling["temperature"]
    if isinstance(temperature, bool) or not isinstance(temperature, (int, float)) or not 0 <= temperature <= 2:
        raise ProfileError("sampling.temperature must be a finite number in [0, 2]")
    if not __import__("math").isfinite(temperature):
        raise ProfileError("sampling.temperature must be finite")
    seed = sampling["seed"]
    if isinstance(seed, bool) or not isinstance(seed, int) or seed < 0:
        raise ProfileError("sampling.seed must be a non-negative integer")

    limits = _object(evaluation["limits"], "spec.evaluation.limits")
    _exact_keys(limits, {"maxRequests", "maxInputTokens", "maxOutputTokens",
                         "maxCost", "currency", "maxConcurrency", "timeoutSeconds"},
                "spec.evaluation.limits")
    for field in ("maxRequests", "maxInputTokens", "maxOutputTokens",
                  "maxConcurrency", "timeoutSeconds"):
        _positive_int(limits[field], f"spec.evaluation.limits.{field}")
    amount = limits["maxCost"]
    if not isinstance(amount, str) or not _AMOUNT.fullmatch(amount):
        raise ProfileError("maxCost must be a non-negative decimal string with at most 6 places")
    try:
        if not Decimal(amount).is_finite() or Decimal(amount) <= 0:
            raise ProfileError("maxCost must be finite and greater than zero")
    except InvalidOperation as exc:
        raise ProfileError("maxCost is not a valid decimal") from exc
    if not _CURRENCY.fullmatch(limits["currency"] if isinstance(limits["currency"], str) else ""):
        raise ProfileError("currency must be a three-letter uppercase code")

    tenant = parts["tenant"]
    _text(tenant["identitySource"], "spec.tenant.identitySource")
    if tenant["dataClassification"] not in ("public", "internal", "confidential", "restricted", "synthetic"):
        raise ProfileError("unsupported data classification")

    network = parts["network"]
    mode = network["egressMode"]
    destinations = network["destinations"]
    if mode not in ("deny-by-default", "allowlist") or not isinstance(destinations, list):
        raise ProfileError("invalid network egress policy")
    if any(not isinstance(item, str) or not item.strip() for item in destinations):
        raise ProfileError("network destinations must be non-empty strings")
    if len(set(destinations)) != len(destinations):
        raise ProfileError("network destinations must be unique")
    allowed = set(allowed_destinations)
    if mode == "deny-by-default" and destinations:
        raise ProfileError("deny-by-default profiles cannot declare destinations")
    if mode == "allowlist" and not destinations:
        raise ProfileError("allowlist mode requires at least one destination")
    unknown = set(destinations) - allowed
    if unknown:
        raise ProfileError("destinations not approved by trusted deployment policy: " + ", ".join(sorted(unknown)))

    handling = parts["dataHandling"]
    if type(handling["retainPrompts"]) is not bool or type(handling["redactTelemetry"]) is not bool:
        raise ProfileError("dataHandling values must be booleans")
    if handling["retainPrompts"] and handling["redactTelemetry"] is not True:
        raise ProfileError("prompt retention requires redacted telemetry")

    enforcement = parts["enforcement"]
    if any(enforcement[key] is not True for key in
           ("requirePinnedModel", "requireBudgetReservation", "failClosed")):
        raise ProfileError("pinned model, budget reservation and fail-closed enforcement are mandatory")
    return profile


def load_profile(path, allowed_destinations=()):
    """Load JSON and validate it; YAML parsing is intentionally not implicit."""
    with open(path, encoding="utf-8") as handle:
        profile = json.load(handle)
    return validate_profile(profile, allowed_destinations)
