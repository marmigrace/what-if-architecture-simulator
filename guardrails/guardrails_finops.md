# FinOps Guardrails (Azure)

Each rule has a stable ID. Reviewers must cite the ID for every finding.

## FIN-01 — Mandatory cost tags on all resources
- **Rule:** Every resource group and resource carries the tags `cost-center`, `owner`, `environment`, and `application`. Enforced by Azure Policy (`deny` in prod, `audit` in non-prod).
- **Applies when:** Always.
- **Evidence required:** Tag list in IaC, policy assignment.
- **Default severity:** High if tagging is not mentioned.

## FIN-02 — Auto-shutdown / scale-to-zero for non-production
- **Rule:** Dev/test environments must auto-shutdown outside business hours or scale to zero. Non-prod databases use the smallest viable tier or serverless auto-pause.
- **Applies when:** Any non-prod environment is provisioned.
- **Evidence required:** Schedules, autoscale rules, non-prod SKU list.
- **Default severity:** Medium.

## FIN-03 — Justify multi-region active-active when budget is Lean
- **Rule:** Multi-region active-active (or duplicated premium tiers in a second region) roughly doubles run cost. When Budget Posture is `Lean / MVP` it requires a written business justification (revenue at risk, regulatory mandate). Prefer active-passive / warm standby or geo-backup restore.
- **Applies when:** Availability Target is `Critical (Multi-Region)` or the design proposes multi-region.
- **Evidence required:** Cost estimate for both regions, justification signed by the budget owner.
- **Default severity:** Blocker when Lean without justification, Medium when Balanced, Low when Enterprise.

## FIN-04 — Minimise cross-region egress
- **Rule:** Avoid chatty synchronous cross-region calls and full-dataset replication where not required. Estimate inter-region data transfer and keep reads region-local.
- **Applies when:** Multi-region designs or cross-region dependencies.
- **Evidence required:** Data-transfer estimate (GB/month).
- **Default severity:** Medium.

## FIN-05 — Right-size managed database tiers
- **Rule:** Managed database SKUs (Azure SQL, Cosmos DB, PostgreSQL Flexible Server) must be sized from measured or modelled load. Premium/Business Critical tiers need a throughput or latency justification; consider reserved capacity for steady prod workloads.
- **Applies when:** Any managed database.
- **Evidence required:** Load model, chosen SKU, reservation decision.
- **Default severity:** High when Lean with an unjustified premium tier, Low otherwise.

## FIN-06 — Prefer serverless / consumption for spiky workloads
- **Rule:** Workloads with low or highly variable utilisation use consumption-based services (Azure Functions Flex Consumption, Container Apps scale-to-zero, Cosmos DB serverless) instead of always-on dedicated compute.
- **Applies when:** Traffic is bursty, seasonal, or < 30% average utilisation.
- **Evidence required:** Traffic profile, compute model.
- **Default severity:** Medium.
