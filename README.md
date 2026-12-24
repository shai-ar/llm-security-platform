# LLM Security Platform

Part of the [Engineering Portfolio](https://github.com/shai-ar/engineering-portfolio). Explore the [engineering lessons](https://github.com/shai-ar/engineering-portfolio/tree/main/lessons) and [related learning material](https://github.com/shai-ar/engineering-portfolio/blob/main/lessons/008-approval-lifecycle/README.md). This repository retains its specialist reference implementation and tests; the portfolio provides the shared learning path.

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

Run `python -m unittest -v test_indirect_injection`. Synthetic reader output contains instruction-like text; explicitly constructed follow-up proposals attempt cross-tenant access, unauthorized records, shell execution, forged approval and budget reset. The trusted identity and shared budget remain outside the output. These tests exercise deterministic policy enforcement, not model susceptibility or injection detection; the bounded scripted loop below now exercises feedback across successive tool proposals. The adapter returns untrusted text unchanged; downstream consumers must treat it as data. Rollback: revert the fixture increment without changing the authorization boundary.

## Tenant-scoped data access

[SQLite adapter](tenant_store.py) and [tests](test_tenant_store.py) connect the existing authorization and atomic budget to parameterized SQL with a composite tenant/record key. Only the record identifier comes from the request; identity, database connection, budget and executor are trusted inputs. The fixture loader uses an explicit transaction and rolls back on failure. Run `python -m unittest -v test_tenant_store` and `python -m unittest discover -v`. Six tests cover isolation, parameter binding, malformed requests, denied access, rollback and nested transactions. SQLite requires no external service; PostgreSQL row-level security is an alternative for distributed applications. Stable trusted snapshots and connection ownership are caller requirements. HTTP authentication, audit telemetry, production migrations and distributed budgets are outside scope. Rollback: revert this additive adapter and tests; no existing API or schema migration is required. Relevant control evidence: OWASP access control/injection, ISO 27001 A.8.29 and NIST AI RMF Measure; not certification or conformity.

## Stable execution snapshot reference

[snapshot.py](snapshot.py) captures validated authorization inputs and execution identifiers before reserving shared capacity. Run `python -m unittest -v test_snapshot` and `python -m unittest discover -v`. Tests cover post-capture mutation, denial, malformed identity, exhaustion and adapter failure. Caller synchronization during capture is required; revocation, hostile in-process code and distributed budgets are outside scope. Copying permissions costs linear time and memory; immutable upstream identities are an alternative. No deployment. Rollback: revert this additive increment.

## Combined authorization and data access

Pass `execute_snapshot` to `read_record` to bind the authorized tenant and record before reserving capacity. Run `python -m unittest -v test_combined` and `python -m unittest discover -v`. Three synthetic cases cover post-capture identity mutation, cross-tenant record absence and exhaustion, and denial without capacity consumption. Caller synchronization and connection ownership remain required. See the [combined integration evidence](https://github.com/shai-ar/llm-security-platform/issues/3#issuecomment-7887560037). The combined implementation was merged at `f560603d98a1165b0ec1cd40862228f5f6a01aef`; main-branch [regression and security](https://github.com/shai-ar/llm-security-platform/actions/runs/50681008085) and [secret audit](https://github.com/shai-ar/llm-security-platform/actions/runs/50681007911) completed successfully. The regression workflow covers unittest discovery, Bandit 1.8.6 across five targets and the scanner-error gate. These are revision-specific scripted tests, not live-model robustness results. No deployment. Rollback: revert the combined increment through review, preserving the existing policy and budget controls.

## Bounded scripted agent loop

[Agent loop](agent_loop.py) and [integration/evaluation fixtures](test_agent_loop.py) compose the shared atomic budget, stable authorization snapshot and tenant-scoped SQLite adapter. The local proposer receives the previous observation (including untrusted authorized record text); it cannot supply trusted identity, tool registry or budget. The full proposed tenant/tool/record is checked before reservation, including malformed and instruction-like follow-ups. A bounded 1–16 proposal loop stops on completion, step exhaustion, proposer error or adapter failure; denied proposals do not spend capacity, a reserved failed adapter is not refunded, and audit events record only step/outcome. Run:

```sh
python -m unittest -v test_agent_loop
python -m unittest discover -v
```

Ten deterministic cases exercise real in-memory SQLite reads, actual feedback from an injection-like record, cross-tenant and unsupported tool denials, forged approval and malformed input, budget reset/exhaustion, post-capture identity mutation, missing records, redacted failure and step bounds. The legacy adapter still accepts a record-only request; the new adapter accepts the full untrusted proposal and delegates to the same parameterized SQL query and snapshot authorization. Existing SAST targets are preserved and the agent loop is added to the gate.

This is a credential-free scripted policy evaluation, not a live-model robustness score or injection detector. The trusted local callback, database connection, initial identity capture and process isolation remain caller responsibilities; step bounds do not limit callback wall time. A live model runner needs a separately approved model, versioned dataset, reproducible sampling parameters, allowed network/cost scope, timeout/cancellation and a comparison rubric. Distributed budgets, revocation and production deployment remain outside this reference. Rollback: revert the new loop, full-proposal adapter, tests, CI target and this section together; preserve existing authorization and budget behavior.

## Versioned enterprise evaluation profiles

The v1alpha1 contract is defined in [JSON Schema](profiles/evaluation-profile-v1alpha1.schema.json) and enforced by the dependency-free [Python validator](profile_validator.py). Validate parsed JSON with `validate_profile(profile, allowed_destinations)`; the destination allowlist must come from trusted deployment policy, never from the profile. An empty trusted allowlist permits only deny-by-default profiles with no destinations.

Run `python -m unittest -v test_profile_validator` and `python -m unittest discover -v`. The tests cover required/pinned model identity, strict unknown-field rejection, integer and decimal budget boundaries, fail-closed enforcement, prompt-retention/redaction constraints and trusted egress allowlists. JSON is the executable interchange format for this increment; YAML examples in the architecture document remain illustrative until a separately reviewed YAML parser and equivalent validation are added.

The validator is a local contract check, not an enforcement point or distributed budget authority. Callers must obtain identity, destination approvals, secrets and budget reservations from trusted runtime services. It does not invoke a model or network, and it does not establish cloud/Kubernetes readiness. Rollback: revert this additive schema, validator, tests, CI target and README section together.

## Durable single-host budget reservation reference

[SQLite budget implementation](sqlite_budget.py) and [tests](test_sqlite_budget.py) provide a persistent, transactionally serialized reservation ledger for one host or a single-writer local persistent volume. Each reservation atomically consumes one request and an integer number of cost micros; a tenant/budget/idempotency key prevents duplicate charging on retries. Reusing a key with a different cost is rejected. Budget definitions are immutable after creation. Run `python -m unittest -v test_sqlite_budget` and `python -m unittest discover -v`.

This reference uses SQLite `BEGIN IMMEDIATE`, WAL mode, parameterized SQL, foreign keys and independent connections. Seventeen tests cover concurrent reservations across connections, request and cost ceilings, idempotent retries, tenant isolation, immutable limits, validation (including signed 64-bit SQLite integer bounds, non-finite timeouts and NUL paths), persistence after reopen, settlement/release transitions and migration from the reservation-only schema. Integer cost micros avoid floating-point accounting; callers must define a consistent currency scale and convert provider charges conservatively. Reservations now have explicit `reserved`, `settled` and `released` states. `settle` is idempotent for the same actual cost, adjusts the estimate to actual integer micros, and leaves the reservation unchanged if the actual cost would exceed the cap; the caller must reconcile or obtain additional authorized budget. `release` refunds an unused reservation exactly once; settled reservations cannot be released and released idempotency keys cannot be reused. After a crash, unresolved reservations remain reserved and require an operator/provider reconciliation decision; do not automatically release uncertain work. Tests cover duplicate settlement/release, conflicting terminal transitions and over-cap settlement rollback. SQLite remains single-host only; use a transactional shared database for multi-replica operation. Rollback: remove this additive module, tests, SAST target and README section; the process-local AtomicBudget API remains unchanged.

## Portable enterprise deployment architecture

The [portable platform architecture](docs/portable-platform-architecture.md) defines the proposed Kubernetes, cloud/hybrid, model-adapter, enterprise evaluation-profile and GitHub Pages boundaries. It is an architecture baseline, not a deployed service or implemented adapter. The current budget is a single-host SQLite reference and the current evaluation loop is scripted; distributed budgets, live-model evaluation and production deployment require separate implementation and validation.


## Provider usage reconciliation reference

[Provider event adapter](provider_reconciliation.py) binds one authenticated provider usage event to one reservation settlement in the same SQLite transaction. Duplicate delivery of the identical event is a no-op; reuse of an event ID with a different payload, or a second event for the same reservation, is rejected. An over-cap event rolls back both the settlement and event record so an operator can reconcile capacity and retry safely.

Run `python -m unittest -v test_provider_reconciliation` and `python -m unittest discover -v`. Seven focused tests cover idempotent delivery, changed-payload event-ID reuse, competing event identities, over-cap rollback/retry, tenant/released-reservation rejection, provider-scoped event identity and concurrent duplicate delivery (eight workers, exactly one settlement).

The adapter performs no HTTP, webhook verification, identity derivation or currency conversion. The caller must authenticate provider events, derive tenant identity from trusted workload context and convert charges to the ledger's documented integer-micros scale. This is a single-host SQLite reference, not a distributed event processor or production provider integration. The adapter is included in the eight-target Bandit CI gate. No deployment or live-model evaluation is claimed. Rollback: remove the additive adapter, tests, SAST target and this section while preserving the existing reservation/settlement implementation.
