# Security Guardrails (Azure)

Each rule has a stable ID. Reviewers must cite the ID for every finding.

## SEC-01 — No public endpoints for PII or Regulated data
- **Rule:** Data stores and APIs that hold or process `Customer PII` or `Regulated / Financial` data must not expose a public network endpoint. Use Private Endpoints / VNet integration and set `publicNetworkAccess = Disabled`.
- **Applies when:** Data Sensitivity is `Customer PII` or `Regulated / Financial`.
- **Evidence required:** Network diagram or IaC showing private endpoints and disabled public access.
- **Default severity:** Blocker for Regulated, High for PII, Low for Internal.

## SEC-02 — Encryption in transit and at rest (CMK for Regulated)
- **Rule:** TLS 1.2+ for all traffic. Encryption at rest is mandatory; `Regulated / Financial` workloads must use customer-managed keys (CMK) in Azure Key Vault (Premium/HSM-backed) with key rotation ≤ 12 months.
- **Applies when:** Always; CMK only when Regulated.
- **Evidence required:** TLS policy, Key Vault key URI, rotation policy.
- **Default severity:** High for Regulated without CMK, Medium otherwise.

## SEC-03 — Managed identity, no hardcoded secrets
- **Rule:** Workload-to-Azure authentication uses Managed Identity / Entra ID workload identity. Third-party secrets (API keys, webhook signing keys) live in Key Vault and are referenced, never stored in code, config files, or pipeline variables in plain text.
- **Applies when:** Always.
- **Evidence required:** Identity design, Key Vault references, secret scanning enabled on the repo.
- **Default severity:** Blocker if hardcoded secrets are present.

## SEC-04 — Centralised audit logging
- **Rule:** Control-plane (Activity Log) and data-plane diagnostic logs flow to the central Log Analytics workspace / Microsoft Sentinel with ≥ 1 year retention for Regulated workloads (90 days otherwise).
- **Applies when:** Always; retention depends on sensitivity.
- **Evidence required:** Diagnostic settings, retention configuration.
- **Default severity:** High for Regulated, Medium otherwise.

## SEC-05 — WAF / API Gateway for external traffic
- **Rule:** All internet-facing HTTP traffic enters through Azure Front Door Premium with WAF (OWASP managed ruleset) or Application Gateway WAF v2, and APIs are published via Azure API Management with rate limiting and JWT validation.
- **Applies when:** Any externally reachable endpoint (customer- or partner-facing).
- **Evidence required:** Ingress path diagram, WAF policy mode = Prevention.
- **Default severity:** High for external endpoints.

## SEC-06 — Least-privilege RBAC
- **Rule:** Azure RBAC and application roles are assigned to Entra ID groups, scoped to the narrowest resource. No standing `Owner`/`Contributor` for humans in production; use PIM for just-in-time elevation.
- **Applies when:** Always.
- **Evidence required:** Role assignment matrix, PIM configuration.
- **Default severity:** Medium (High if PII/Regulated data is readable by broad groups).
