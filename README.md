# LLM Security Platform

AI-assisted synthetic reference for excessive agency and untrusted model tool proposals. A deterministic policy outside the model restricts tool, tenant, record and remaining call budget. Run `python -m unittest discover -v` with Python 3.11+. CI runs Bandit static analysis.

## Design and alternatives
Model output is data, never authority. Trusted identity and record permissions are supplied upstream. A read-only adapter receives only authorized identifiers. Alternatives include capability tokens, centralized ABAC, sandboxed execution, human approvals and atomic persistent budgets. The local budget is not concurrency-safe; prompt injection detection, live model evaluations, output filtering and remote MCP security remain separate work. No production deployment or OWASP certification claimed.

[Policy](guard.py) | [Tests](test_guard.py) | [CI](.github/workflows/ci.yml)

## Trusted identity contract

The authorization boundary rejects malformed identities before invoking the read-only adapter. Identity must be a plain dictionary with a nonblank string tenant and scopes/records supplied as lists, tuples, sets or frozen sets of nonblank strings. String and dictionary permission collections are rejected to prevent substring or key-based authorization. Empty collections grant no access. Proposals require exactly tool, tenant and record string fields; matching is exact.

Run `python -m unittest discover -v` or `python -m unittest -v test_identity_contract` (Python 3.11+). [Identity regression tests](test_identity_contract.py) cover malformed identities, valid collections, invalid budgets and tenant isolation. The push workflows for commit [306406d](https://github.com/shai-ar/llm-security-platform/commit/306406d0e2633474156d38abaad733c0e08801f9) reported success; later commits require their own CI evidence.

### Threat model and decision

Validate at the deterministic policy boundary rather than trusting caller type hints or coercing strings into collections. This adds no dependencies and costs linear time in permission collection size. Upstream authentication, immutable snapshots, bounded input sizes and distributed state remain outside this reference. The separate [atomic-budget draft](https://github.com/shai-ar/llm-security-platform/pull/6) requires combined regression validation. Rollback: revert this focused increment through review; note that doing so restores the previous permissive input contract.

Illustrative evidence mapping: SOC 2 CC6/CC8, ISO 27001 A.8.26/A.8.29, ISO 42001 risk treatment, NIST AI RMF MEASURE/MANAGE and OWASP LLM06. EU AI Act applicability is not assessed. No certification or production deployment claimed. See the complementary [DevSecOps release-policy reference](https://github.com/shai-ar/devsecops-platform).

## Rights and responsible contributions

[Rights notice](NOTICE.md) · [Security policy](SECURITY.md) · [Contribution policy](CONTRIBUTING.md).
