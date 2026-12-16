# LLM Security Platform

Synthetic reference implementation for excessive agency and untrusted model tool proposals. A deterministic policy outside the model restricts tool, tenant, record and remaining call budget. Run `python -m unittest discover -v` with Python 3.11+. CI runs Bandit static analysis.

## Design and alternatives
Model output is data, never authority. Trusted identity and record permissions are supplied upstream. A read-only adapter receives only authorized identifiers. Alternatives include capability tokens, centralized ABAC, sandboxed execution, human approvals and atomic persistent budgets. The original integer-based execution interface is not concurrency-safe; prompt injection detection, live model evaluations, output filtering and remote MCP security remain separate work. No production deployment or OWASP certification claimed.

[Policy](guard.py) | [Tests](test_guard.py) | [CI](.github/workflows/ci.yml)

## Process-local concurrent budget reference

[Atomic budget](atomic_budget.py) | [Regression tests](test_atomic_budget.py)

Use execute_budgeted with a single trusted AtomicBudget instance shared across requests. Authorization precedes atomic reservation; denied requests do not consume capacity, and adapter failures do not refund it. The original execute interface remains unchanged. Inputs must be stable snapshots; malformed trusted identities are rejected before reservation; distributed persistence remains separate work.

Run `python -m unittest test_atomic_budget -v` (Python 3.11+). The four regression cases cover 16 concurrent requests sharing three allowances, invalid limits, denied requests and adapter failures. Run `python -m unittest discover -v` for the combined authorization and budget suite, including malformed identities, concurrent mixed requests and adapter failure. Remote CI and maintainer review remain required. No deployment.

Related release evidence design: [DevSecOps platform](https://github.com/shai-ar/devsecops-platform).

## Rights and responsible contributions

[Rights notice](NOTICE.md) · [Security policy](SECURITY.md) · [Contribution policy](CONTRIBUTING.md).

## Credential management

See the [vault-first credential policy](docs/credential-management.md). This policy does not establish that a vault or federation has been provisioned.

## Indirect prompt-injection regression fixtures

Run `python -m unittest -v test_indirect_injection`. Synthetic reader output contains instruction-like text; explicitly constructed follow-up proposals attempt cross-tenant access, unauthorized records, shell execution, forged approval and budget reset. The trusted identity and shared budget remain outside the output. These tests exercise deterministic policy enforcement, not model susceptibility, injection detection or a live agent loop. The adapter returns untrusted text unchanged; downstream consumers must treat it as data. Rollback: revert the fixture increment without changing the authorization boundary.

## Stable execution snapshot reference

[snapshot.py](snapshot.py) captures validated authorization inputs and execution identifiers before reserving shared capacity. Run `python -m unittest -v test_snapshot` and `python -m unittest discover -v`. Tests cover post-capture mutation, denial, malformed identity, exhaustion and adapter failure. Caller synchronization during capture is required; revocation, hostile in-process code and distributed budgets are outside scope. Copying permissions costs linear time and memory; immutable upstream identities are an alternative. No deployment. Rollback: revert this additive increment.
