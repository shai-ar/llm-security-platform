# LLM Security Platform

Synthetic reference implementation for excessive agency and untrusted model tool proposals. A deterministic policy outside the model restricts tool, tenant, record and remaining call budget. Run `python -m unittest discover -v` with Python 3.11+. CI runs Bandit static analysis.

## Design and alternatives
Model output is data, never authority. Trusted identity and record permissions are supplied upstream. A read-only adapter receives only authorized identifiers. Alternatives include capability tokens, centralized ABAC, sandboxed execution, human approvals and atomic persistent budgets. The local budget is not concurrency-safe; prompt injection detection, live model evaluations, output filtering and remote MCP security remain separate work. No production deployment or OWASP certification claimed.

[Policy](guard.py) | [Tests](test_guard.py) | [CI](.github/workflows/ci.yml)

## Rights and responsible contributions

[Rights notice](NOTICE.md) · [Security policy](SECURITY.md) · [Contribution policy](CONTRIBUTING.md).
