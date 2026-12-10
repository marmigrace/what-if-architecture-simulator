# Reliability Guardrails (Azure)

Each rule has a stable ID. Reviewers must cite the ID for every finding.

## REL-01 — No single points of failure for High / Critical availability
- **Rule:** When Availability Target is `High (Zone-Redundant)` or `Critical (Multi-Region)`, every tier (ingress, compute, data, messaging) must be zone-redundant (availability zones enabled, ≥ 2 instances / ZRS storage / zone-redundant DB).
- **Applies when:** Availability is High or Critical.
- **Evidence required:** SKU and zone configuration per tier.
- **Default severity:** Blocker.

## REL-02 — Automated backups with tested RPO / RTO
- **Rule:** Every stateful component has automated backups, documented RPO/RTO targets, and a restore test executed at least quarterly. Regulated workloads keep immutable backups.
- **Applies when:** Always for stateful components.
- **Evidence required:** Backup policy, last restore-test date, RPO/RTO numbers.
- **Default severity:** High for Regulated or PII data, Medium otherwise.

## REL-03 — Multi-region failover for Critical availability
- **Rule:** `Critical (Multi-Region)` workloads deploy to a paired secondary region with automated or runbook-driven failover (Front Door / Traffic Manager, geo-replicated data such as SQL failover groups) and an annual failover drill.
- **Applies when:** Availability is Critical.
- **Evidence required:** Secondary region design, failover runbook, drill results.
- **Default severity:** Blocker.

## REL-04 — Circuit breakers and retries for external dependencies
- **Rule:** Calls to external/partner systems use timeouts, retries with exponential backoff and jitter, circuit breakers, and idempotency keys. Inbound webhooks are queued (Service Bus) before processing.
- **Applies when:** Any external or partner dependency.
- **Evidence required:** Resilience policy (e.g. Polly / API Management retry policy), queueing design.
- **Default severity:** High.

## REL-05 — Health probes and observability
- **Rule:** Every service exposes liveness/readiness endpoints wired to the load balancer, emits telemetry to Application Insights, and has SLO-based alerts routed to an on-call rotation.
- **Applies when:** Always.
- **Evidence required:** Probe configuration, SLOs, alert rules.
- **Default severity:** Medium.

## REL-06 — Graceful degradation under load
- **Rule:** Define load-shedding behaviour: rate limits, queue-based load levelling, and degraded read-only or cached modes when dependencies fail. Autoscale limits are set and load-tested.
- **Applies when:** Customer-facing or peak-sensitive workloads.
- **Evidence required:** Load test results, degradation modes.
- **Default severity:** Medium.
