# Portable platform architecture

**Status:** proposed architecture baseline; not an implemented deployment.
**Scope:** Kubernetes, managed cloud, private cloud and on-premises deployment; configurable model providers and enterprise evaluation profiles.

This document defines the intended seams before runtime packaging is added. It does not claim that this repository currently exposes a network service, Kubernetes chart, cloud integration, model-provider SDK, distributed budget ledger or production deployment.

## Goals and non-goals

The platform should be deployable without forking its security policy for each model provider or cloud. Environment-specific integrations belong behind narrow adapters; policy decisions and evidence contracts remain portable.

GitHub Pages is a public documentation and portfolio surface only. It must not host runtime APIs, tenant data, private evaluation results, credentials or control-plane configuration.

Initial non-goals are a universal cloud abstraction, automatic provider discovery, arbitrary user-supplied plugins, unrestricted outbound networking, and production-grade distributed accounting before its consistency and failure semantics are implemented.

## Logical architecture and trust boundaries

1. **Ingress/API:** authenticates the caller and establishes a trusted tenant and workload identity. Client/model output cannot assert these values.
2. **Policy decision point:** validates tenant, action, resource, model allowlist, data classification and evaluation profile. It is independent of model output.
3. **Budget authority:** atomically reserves request, token and monetary capacity before dispatch. The current repository's `AtomicBudget` is process-local; it is not safe as a multi-replica Kubernetes budget authority. A distributed implementation must define transaction/isolation, idempotency, expiry, reconciliation and fail-closed behavior before horizontal scaling.
4. **Model adapter:** translates a normalized request to a pinned provider/model/version. It cannot change tenant identity, authorization or budget decisions. Provider errors and timeouts are explicit outcomes.
5. **Tool/data adapters:** receive only policy-authorized identifiers and narrow capabilities. Treat retrieved content and tool output as untrusted data.
6. **Evaluation runner:** binds a run to an immutable profile, dataset version, sampling parameters, model revision, network boundary and budget. Offline synthetic tests and live-model evaluations are distinct evidence classes.
7. **Audit/evidence:** records decision identifiers, profile digest, model identity, budget reservation/outcome and redacted trace references. Do not record secrets or raw sensitive prompts by default.
8. **Deployment adapters:** bind identity, secrets, storage and telemetry to the target environment without moving policy into provider-specific code.

Trust flows from authenticated workload identity and versioned policy toward constrained adapters. Model responses, retrieved documents, tool output and client-supplied profile fragments are untrusted. A policy or budget service failure must not result in an allow decision.

## Declarative enterprise profile

The repository now publishes an executable v1alpha1 JSON profile contract in [the JSON Schema](../profiles/evaluation-profile-v1alpha1.schema.json), enforced by the dependency-free [Python validator](../profile_validator.py). This YAML is an **illustrative design sketch only**: it is not accepted runtime input, and the JSON Schema does not define a YAML parser or establish semantic equivalence for this sketch. Treat YAML as design notation until a separately versioned parser and equivalent negative/compatibility tests are reviewed.

```yaml
apiVersion: platform.example/v1alpha1
kind: EvaluationProfile
metadata:
  name: private-model-evaluation
spec:
  model:
    provider: adapter-name
    modelId: approved-model-id
    version: pinned-model-revision
  evaluation:
    mode: offline
    dataset: synthetic-defensive-v1
    sampling:
      temperature: 0
      seed: 42
    limits:
      maxRequests: 100
      maxInputTokens: 200000
      maxOutputTokens: 50000
      maxCost: "10.00"
      currency: USD
      maxConcurrency: 2
      timeoutSeconds: 30
  tenant:
    identitySource: workload-identity
    dataClassification: synthetic
  network:
    egressMode: deny-by-default
    destinations:
      - model-adapter-egress
  dataHandling:
    retainPrompts: false
    redactTelemetry: true
  enforcement:
    requirePinnedModel: true
    requireBudgetReservation: true
    failClosed: true
```

Validation requirements:

- Reject unknown or unsupported API versions, missing mandatory values, unpinned models where pinning is required, negative/non-finite limits, invalid currency/amount combinations and unrecognized destinations.
- Treat cost as a currency-aware decimal, never binary floating-point. Define whether reservations use estimated or maximum cost and how unused capacity is reconciled.
- Enforce multiple independent limits: requests, input/output tokens, concurrency, wall-clock time and monetary spend. No single counter substitutes for the others.
- Bind profile and dataset digests into the run manifest. Changing a profile creates a new immutable run identity.
- Never accept a profile's tenant, role or network claims as proof of identity. Resolve identity through a trusted integration.
- Missing budget, policy or egress enforcement is a denial, not a permissive default.

## Provider-neutral interfaces

Keep the core contracts small and explicit:

| Port | Core responsibility | Environment-specific adapter |
|---|---|---|
| Identity | authenticated principal, tenant and workload claims | OIDC/workload identity, enterprise IdP |
| Model inference | pinned model invocation, normalized response/error and usage | hosted API, private endpoint, local inference |
| Budget | atomic reservation, settlement and idempotent lookup | transactional database or managed ledger |
| Secrets | resolve named secret references at runtime | cloud secret manager, Vault, Kubernetes CSI integration |
| Data | tenant-scoped read/write contract | SQLite for tests; managed SQL/object storage in deployments |
| Egress | allow only declared destinations | egress proxy, firewall, service mesh and Kubernetes NetworkPolicy |
| Telemetry | redacted structured events and trace context | OpenTelemetry collector and enterprise backend |

Do not put provider SDK types into policy functions. Adapter conformance tests should cover success, timeout, malformed response, rate limiting, partial usage, cancellation, duplicate request and provider outage. Secrets are references, not values, in profile files.

## Kubernetes deployment baseline

A future chart/manifests package should make secure behavior the default:

- non-root UID, read-only root filesystem, dropped Linux capabilities, seccomp RuntimeDefault and no privileged mode or host namespaces;
- CPU/memory requests and limits, bounded ephemeral storage, startup/readiness/liveness probes and graceful termination;
- dedicated ServiceAccount, least-privilege RBAC and workload identity; no long-lived cloud keys in images or ConfigMaps;
- default-deny ingress/egress NetworkPolicies with explicit DNS and model-adapter egress; verify enforcement by the selected CNI and cloud network;
- external secret references, encryption at rest and rotation procedures; never commit populated Secret manifests;
- separate API, policy/budget and evaluation worker identities and scaling boundaries; do not horizontally scale the current process-local budget implementation as if it were distributed;
- immutable image digests, signed build provenance, SBOM, vulnerability gates and environment-specific promotion approvals;
- disruption budgets, topology constraints and resource quotas where the target cluster supports them;
- documented rollback to a prior immutable image/configuration pair, with budget and audit reconciliation behavior specified.

Helm is a packaging option, not a requirement. Plain Kubernetes manifests and GitOps overlays should remain viable. Cloud-specific IAM, storage classes, ingress and secret integrations belong in overlays or adapters, not the portable core.

## Cloud and hybrid portability

Target Kubernetes distributions and managed services through tested compatibility profiles, not claims of universal compatibility. Keep cloud integrations optional and explicit: identity federation, key management, private networking, storage, registry, telemetry and policy enforcement. Provide a local synthetic profile for development and separate examples for managed cloud, private cluster and on-premises operation only when those examples have been tested.

Avoid a lowest-common-denominator abstraction that hides important provider differences. Document each adapter's guarantees, failure modes, permissions and cost implications.

## Evaluation reproducibility and cost controls

A run manifest should bind: profile schema/version and digest; model provider, identifier and immutable revision; dataset identifier/version/digest; sampling parameters and seed; evaluator version; network policy identifier; tenant/workload identity reference; budget limits and currency; start/end time; usage and settlement; outcome; artifact digests.

Offline policy fixtures can run in ordinary CI. Live-model runs require separately authorized credentials, an explicit provider/model revision, approved dataset and data handling, sampling plan, allowed destinations, hard spend/request/time caps and cancellation behavior. CI must not silently call a paid model. Report policy regression metrics separately from model-quality or model-robustness metrics.

## GitHub Pages and documentation delivery

Publish only architecture, setup instructions, versioned configuration references, threat models, synthetic examples and public test/evidence summaries. Build the site from reviewed source on a dedicated documentation workflow with least-privilege token permissions and dependency pinning. Do not expose private runner logs, real tenant identifiers, prompts, model credentials, private endpoints or unredacted evaluation artifacts. Pages publication is not a deployment of the platform runtime.

## Delivery gates

1. **Architecture:** approve the ports, trust boundaries, profile schema and error semantics.
2. **Local contracts:** implement schema validation and adapter protocols with synthetic contract/negative tests.
3. **Service boundary:** add an authenticated API and durable tenant-aware budget reservation; prove concurrency, retry and crash behavior.
4. **Container:** build a non-root image, scan it, generate SBOM/provenance and run reproducible container tests.
5. **Kubernetes:** add manifests/Helm, policy and network tests against a disposable cluster; verify probes, RBAC, default-deny egress, rollout and rollback.
6. **Cloud adapters:** test each provider integration independently, including identity and secret rotation; do not infer portability from a successful local test.
7. **Pages:** publish the reviewed documentation and synthetic evidence index.
8. **Live evaluation/deployment:** require explicit environment, model, data, network, cost and human approval gates. No production deployment is implied by this architecture.

## Rollback and limitations

This documentation-only increment can be reverted without changing runtime behavior. Future runtime changes must be independently reversible by component and preserve existing authorization and release gates. The current agent loop is scripted, its budget is process-local, and its SQLite adapter is a local reference; none establishes multi-replica consistency, model robustness, cloud compatibility or production readiness.

## Evidence and control mapping

This architecture identifies design objectives relevant to least privilege, change control, security testing, AI risk measurement and supply-chain evidence. It is not an implementation attestation, audit result, legal interpretation, certification or claim of conformity with SOC 2, ISO 27001, ISO 42001, NIST AI RMF, OWASP guidance or the EU AI Act. Map controls only after implementation-specific tests and evidence exist.
