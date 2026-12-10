"""Offline demo backend.

Produces deterministic, lever-sensitive agent outputs from keyword rules over the brief,
so the full pipeline (validation, Round 2 selection, verdict floor, diff) can be exercised
without an API key.
"""

from __future__ import annotations

import asyncio
import random
from dataclasses import dataclass
from typing import Callable, Dict, List, Optional

from llm import CallOutcome
from models import (
    ChiefArchitectOutput,
    DebateResponse,
    Finding,
    Round1Output,
    Round2Output,
)

Cond = Callable[[str, Dict[str, str]], Optional[str]]  # returns severity or None


def _has(text: str, *words: str) -> bool:
    return any(w in text for w in words)


def _avail(levers: Dict[str, str]) -> str:
    return levers["availability"].split(" ")[0]  # Standard | High | Critical


def _sens(levers: Dict[str, str]) -> str:
    return levers["sensitivity"].split(" ")[0]  # Internal | Customer | Regulated


def _budget(levers: Dict[str, str]) -> str:
    return levers["budget"].split(" ")[0]  # Lean | Balanced | Enterprise


@dataclass
class Rule:
    agent: str
    rule_id: str
    title: str
    cond: Cond
    finding: str
    recommendation: str


def _sec01(b, lv):
    if not _has(b, "public endpoint", "public internet", "reachable over the internet", "publicly"):
        return None
    return {"Regulated": "Blocker", "Customer": "High", "Internal": "Low"}[_sens(lv)]


def _sec02(b, lv):
    if _has(b, "customer-managed key", "cmk"):
        return None
    return {"Regulated": "High", "Customer": "Medium", "Internal": None}[_sens(lv)]


def _sec03(b, lv):
    return "Blocker" if _has(b, "hardcoded", "hard-coded", "password", "committed to the repo") else None


def _sec04(b, lv):
    if _has(b, "log analytics", "sentinel"):
        return None
    if _has(b, "file system", "after go-live"):
        return "High" if _sens(lv) == "Regulated" else "Medium"
    return "Medium" if _sens(lv) == "Regulated" else None


def _sec05(b, lv):
    if _has(b, "front door", "application gateway", "api management"):
        return None
    if _has(b, "customer-facing", "merchants", "partner"):
        return "High"
    return None


def _sec06(b, lv):
    if _has(b, "any authenticated employee", "all policies"):
        return {"Regulated": "High", "Customer": "High", "Internal": "Low"}[_sens(lv)]
    return None


def _fin01(b, lv):
    return None if _has(b, "cost-center", "tagged") else "High"


def _fin02(b, lv):
    if _has(b, "auto-shuts down", "auto-shutdown", "scale-to-zero"):
        return None
    return "Medium" if _has(b, "running 24/7", "full copies") else None


def _fin03(b, lv):
    if _avail(lv) != "Critical":
        return None
    return {"Lean": "Blocker", "Balanced": "Medium", "Enterprise": "Low"}[_budget(lv)]


def _fin04(b, lv):
    return "Medium" if _avail(lv) == "Critical" else None


def _fin05(b, lv):
    if not _has(b, "business critical", "premium"):
        return None
    return {"Lean": "High", "Balanced": "Medium", "Enterprise": None}[_budget(lv)]


def _fin06(b, lv):
    if _has(b, "consumption", "serverless"):
        return None
    return "Medium" if _has(b, "near-idle", "near zero", "bursty", "peak") else None


def _rel01(b, lv):
    if not _has(b, "single zone", "single-zone", "lrs"):
        return None
    return {"Standard": "Low", "High": "Blocker", "Critical": "Blocker"}[_avail(lv)]


def _rel02(b, lv):
    if _has(b, "restore test", "rpo/rto", "rpo of", "rpo:"):
        return None
    return {"Regulated": "High", "Customer": "High", "Internal": "Medium"}[_sens(lv)]


def _rel03(b, lv):
    return "Blocker" if _avail(lv) == "Critical" else None


def _rel04(b, lv):
    return "High" if _has(b, "webhook", "partner") and not _has(b, "circuit breaker", "retry") else None


def _rel05(b, lv):
    return None if _has(b, "application insights", "health check") else "Medium"


def _rel06(b, lv):
    if _has(b, "load testing will be addressed", "no gateway"):
        return "Medium"
    return None


RULES: List[Rule] = [
    Rule("Security", "SEC-01", "Public endpoint on sensitive data", _sec01,
         "Data path is reachable from the public internet (public endpoint / public hostname) while handling sensitive data.",
         "Disable public network access; use Private Endpoints and VNet integration; restrict ingress to Front Door."),
    Rule("Security", "SEC-02", "Customer-managed keys", _sec02,
         "No customer-managed key (CMK) is specified for data at rest.",
         "Use CMK in Key Vault Premium with a ≤12-month rotation policy for the data tier."),
    Rule("Security", "SEC-03", "Hardcoded secrets", _sec03,
         "Secrets (partner API key / webhook secret / SQL password) are hardcoded in configuration committed to source control.",
         "Move secrets to Key Vault, use Managed Identity for SQL, rotate the exposed keys and enable secret scanning."),
    Rule("Security", "SEC-04", "Centralised audit logging", _sec04,
         "Logs are not centralised; audit trail would be lost on instance recycle.",
         "Send diagnostic and activity logs to the central Log Analytics / Sentinel workspace with required retention."),
    Rule("Security", "SEC-05", "WAF / API gateway", _sec05,
         "External traffic hits the API directly without WAF or API gateway.",
         "Front the API with Azure Front Door Premium (WAF, Prevention mode) and publish via API Management."),
    Rule("Security", "SEC-06", "Broad read access", _sec06,
         "All authenticated users can read all content; no group-scoped access.",
         "Scope read access by Entra ID group where content sensitivity warrants it; use PIM for admin roles."),
    Rule("FinOps", "FIN-01", "Cost tags", _fin01,
         "No cost-allocation tags are mentioned for any resource.",
         "Apply cost-center/owner/environment/application tags via IaC and enforce with Azure Policy."),
    Rule("FinOps", "FIN-02", "Always-on non-prod", _fin02,
         "Dev and Test are full-size copies of Prod running 24/7.",
         "Downsize non-prod SKUs and schedule auto-shutdown / serverless auto-pause."),
    Rule("FinOps", "FIN-03", "Cost of multi-region", _fin03,
         "Critical (Multi-Region) target implies duplicating the stack in a second region, roughly doubling run cost.",
         "Use active-passive warm standby with geo-replicated data instead of active-active; document justification."),
    Rule("FinOps", "FIN-04", "Cross-region egress", _fin04,
         "Multi-region data replication will incur inter-region egress charges that are not estimated.",
         "Estimate GB/month of replication traffic and keep reads region-local."),
    Rule("FinOps", "FIN-05", "Premium database tier", _fin05,
         "Premium / Business Critical database tier chosen without a load model.",
         "Start on General Purpose with a measured load test; buy reserved capacity once steady-state is known."),
    Rule("FinOps", "FIN-06", "Dedicated compute for spiky load", _fin06,
         "Always-on dedicated compute for a workload that is near-idle outside peak windows.",
         "Evaluate Container Apps / Functions consumption plans or scheduled autoscale-in."),
    Rule("Reliability", "REL-01", "Single-zone data tier", _rel01,
         "Data tier is deployed single-zone / LRS — a zone outage takes the service down.",
         "Enable zone redundancy on the database and use ZRS storage; run ≥2 instances across zones."),
    Rule("Reliability", "REL-02", "Backups and RPO/RTO", _rel02,
         "No backup policy, RPO/RTO targets or restore test are defined.",
         "Define RPO/RTO, enable automated backups (immutable for Regulated) and schedule quarterly restore tests."),
    Rule("Reliability", "REL-03", "Multi-region failover", _rel03,
         "Critical availability requires surviving a region outage, but no secondary region or failover is designed.",
         "Deploy to the paired region with SQL failover groups and Front Door failover; run an annual DR drill."),
    Rule("Reliability", "REL-04", "Partner webhook resilience", _rel04,
         "Partner webhook is processed synchronously with no retries, idempotency or circuit breaker.",
         "Queue inbound webhooks on Service Bus; add retries with backoff, idempotency keys and a circuit breaker."),
    Rule("Reliability", "REL-05", "Health probes and SLOs", _rel05,
         "No health probes, SLOs or alerting are described.",
         "Add liveness/readiness probes, Application Insights and SLO-based alerts to on-call."),
    Rule("Reliability", "REL-06", "Peak load degradation", _rel06,
         "No load-shedding or degraded mode for the settlement peak window.",
         "Add rate limits and queue-based load levelling; load test the 17:00–19:00 peak."),
]

# (responder, target_rule_prefix) -> function(levers, finding) -> (stance, argument, compromise) | None
_TENSIONS: Dict[tuple, Callable] = {}


def _tension(responder: str, rule_id: str):
    def deco(fn):
        _TENSIONS[(responder, rule_id)] = fn
        return fn

    return deco


@_tension("FinOps", "REL-03")
def _(lv, f):
    if _budget(lv) == "Enterprise":
        return ("Concede", "Enterprise budget covers a secondary region.", "None")
    return (
        "Challenge",
        f"Full multi-region roughly doubles run cost, which conflicts with the '{lv['budget']}' posture (FIN-03).",
        "Active-passive warm standby in the paired region with geo-replicated DB and scaled-down compute; scale up on failover.",
    )


@_tension("FinOps", "REL-01")
def _(lv, f):
    if _budget(lv) == "Lean":
        return (
            "Propose Compromise",
            "Zone redundancy on Business Critical SQL is cheap relative to multi-region, but extra compute instances add cost.",
            "Enable zone-redundant DB and ZRS storage now; keep compute at 2 instances spread across zones.",
        )
    return None


@_tension("FinOps", "SEC-02")
def _(lv, f):
    return (
        "Propose Compromise",
        "CMK with HSM-backed Key Vault adds licence and operational cost across every data store.",
        "Apply CMK only to the settlement database and backups; use platform-managed keys elsewhere.",
    )


@_tension("FinOps", "SEC-05")
def _(lv, f):
    if _budget(lv) != "Lean":
        return None
    return (
        "Propose Compromise",
        "Front Door Premium plus API Management Premium is a large fixed monthly cost for an MVP.",
        "Use Front Door Premium WAF with API Management Standard v2; revisit Premium when multi-region is needed.",
    )


@_tension("Security", "FIN-03")
def _(lv, f):
    return (
        "Challenge" if _sens(lv) == "Regulated" else "Propose Compromise",
        "Any cost-reduced standby region must carry identical private networking, CMK and logging controls.",
        "Warm standby is acceptable only if the secondary region mirrors SEC-01/SEC-02/SEC-04 controls via the same IaC.",
    )


@_tension("Security", "FIN-05")
def _(lv, f):
    if _sens(lv) != "Regulated":
        return None
    return (
        "Challenge",
        "Downgrading from Business Critical must not remove features we rely on (e.g. zone redundancy, ledger/auditing).",
        "Downsize vCores rather than tier, and keep auditing and TDE with CMK enabled.",
    )


@_tension("Security", "REL-03")
def _(lv, f):
    return (
        "Propose Compromise",
        "A second region doubles the attack surface and key-management scope.",
        "Replicate Key Vault keys and private endpoints to the secondary region through the same pipeline; no manual setup.",
    )


@_tension("Reliability", "FIN-03")
def _(lv, f):
    return (
        "Challenge",
        f"Under '{lv['availability']}', a geo-backup restore alone cannot meet a region-outage RTO.",
        "Warm standby with automated failover groups — not cold restore — as the minimum viable DR.",
    )


@_tension("Reliability", "FIN-05")
def _(lv, f):
    if _avail(lv) == "Standard":
        return None
    return (
        "Challenge",
        "General Purpose tier has slower failover and different zone-redundancy characteristics than Business Critical.",
        "Load-test General Purpose zone-redundant; keep Business Critical only if p99 failover exceeds the RTO.",
    )


@_tension("Reliability", "SEC-01")
def _(lv, f):
    return (
        "Concede",
        "Private endpoints do not reduce availability if deployed per zone/region.",
        "Deploy private endpoints and DNS zones in every region used for failover.",
    )


@_tension("Reliability", "SEC-03")
def _(lv, f):
    return (
        "Concede",
        "Managed identity removes a credential-expiry outage risk.",
        "None",
    )


class DemoBackend:
    kind = "demo"
    model = "demo (offline rules)"

    def __init__(self, latency: float = 0.4):
        self.latency = latency

    async def complete(self, *, phase, agent, system, user, schema, context) -> CallOutcome:
        if self.latency:
            await asyncio.sleep(self.latency * (0.5 + random.random()))
        if schema is Round1Output:
            parsed = self._round1(agent, context["brief"], context["levers"])
        elif schema is Round2Output:
            parsed = self._round2(agent, context["levers"], context["contested"])
        elif schema is ChiefArchitectOutput:
            from orchestrator import deterministic_synthesis

            parsed = deterministic_synthesis(
                context["findings"], context["responses"], context["levers"], context["incomplete"]
            )
        else:  # pragma: no cover
            raise ValueError(f"Unsupported schema {schema}")
        return CallOutcome(parsed=parsed, mode="demo")

    @staticmethod
    def _round1(agent: str, brief: str, levers: Dict[str, str]) -> Round1Output:
        b = brief.lower()
        findings = []
        for rule in RULES:
            if rule.agent != agent:
                continue
            sev = rule.cond(b, levers)
            if sev:
                findings.append(
                    Finding(agent=agent, rule_id=rule.rule_id, severity=sev,
                            finding=rule.finding, recommendation=rule.recommendation)
                )
        return Round1Output(agent=agent, findings=findings)

    @staticmethod
    def _round2(agent: str, levers: Dict[str, str], contested: list) -> Round2Output:
        responses = []
        for f in contested:
            fn = _TENSIONS.get((agent, f.rule_id))
            if not fn:
                continue
            out = fn(levers, f)
            if not out:
                continue
            stance, argument, compromise = out
            title = next(r.title for r in RULES if r.rule_id == f.rule_id)
            responses.append(
                DebateResponse(
                    agent=agent,
                    target_agent=f.agent,
                    topic=f"{f.rule_id}: {title}",
                    stance=stance,
                    argument=argument,
                    proposed_compromise=compromise,
                )
            )
        return Round2Output(agent=agent, responses=responses[:3])
