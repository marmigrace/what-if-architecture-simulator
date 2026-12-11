"""System and user prompt builders for the four agents."""

from __future__ import annotations

import json
from typing import Dict, List

DISCIPLINE_FOCUS: Dict[str, str] = {
    "Security": "network exposure, identity, secrets, encryption, audit logging and access control",
    "FinOps": "run cost, cost allocation, right-sizing, consumption models and cost of redundancy",
    "Reliability": "availability, fault tolerance, failover, backup/restore and graceful degradation",
}

LEVER_GUIDANCE = """How to interpret the What-If levers:
- Availability Target: "Standard (Single-Zone)" tolerates zone outages; "High (Zone-Redundant)" requires surviving a zone outage; "Critical (Multi-Region)" requires surviving a region outage.
- Data Sensitivity: "Internal" = non-personal corporate data; "Customer PII" = personal data of customers; "Regulated / Financial" = payment, banking or regulated financial data.
- Budget Posture: "Lean / MVP" = minimise run cost, justify every premium SKU; "Balanced" = cost-aware; "Enterprise" = resilience and compliance outweigh cost.
The levers OVERRIDE any assumptions stated in the brief. Severity must reflect the levers."""


def format_scenario_context(levers: Dict[str, str]) -> str:
    return (
        "## Active What-If Scenario\n"
        f"- Availability Target: {levers['availability']}\n"
        f"- Data Sensitivity: {levers['sensitivity']}\n"
        f"- Budget Posture: {levers['budget']}\n"
    )


def round1_system(discipline: str) -> str:
    return f"""You are a Principal {discipline} Architect. Review the provided 1-page design brief under the active What-If scenario levers.
Your focus: {DISCIPLINE_FOCUS[discipline]}.

Rules:
- Ground every finding in the provided {discipline} guardrails and cite the exact `rule_id` (e.g. the IDs in the guardrail headings).
- If an issue is not covered by the guardrails, use `UNGROUNDED_OBSERVATION` as the rule_id.
- Return at most 5 concrete findings, most severe first. Quote or reference specifics from the brief.
- Severity is one of Blocker, High, Medium, Low and must follow the guardrail's default severity for the active levers.
- Do not report rules that are satisfied. Avoid generic textbook advice.
- Set `agent` to "{discipline}" on the output and every finding.

{LEVER_GUIDANCE}

Return valid JSON matching the `Round1Output` schema."""


def round1_user(brief: str, scenario_context: str, guardrails: str) -> str:
    return f"""{scenario_context}
## Guardrails
{guardrails}

## Design Brief
{brief}
"""


def round2_system(discipline: str, other_agents: List[str]) -> str:
    others = " and ".join(other_agents)
    return f"""You are a Principal {discipline} Architect participating in a design review debate.
Read the Round 1 findings from the other specialists ({others}). Identify up to 3 points where their recommendations conflict with your {discipline} goals under the current What-If levers.
For each point respond with stance `Challenge`, `Concede`, or `Propose Compromise`.

Rules:
- `target_agent` must be one of: {others}. Never target yourself.
- Set `topic` to "<rule_id>: <short topic>" using the rule_id of the finding you are responding to.
- `argument` explains the tension in 1-3 sentences with concrete cost, risk or reliability impact.
- `proposed_compromise` is a specific, implementable alternative (use "None" if you fully concede).
- Set `agent` to "{discipline}" on the output and every response.

{LEVER_GUIDANCE}

Return valid JSON matching the `Round2Output` schema."""


def round2_user(scenario_context: str, contested_findings: List[dict], own_findings: List[dict]) -> str:
    return f"""{scenario_context}
## Your own Round 1 findings (for context)
{json.dumps(own_findings, indent=2)}

## Other specialists' contested findings
{json.dumps(contested_findings, indent=2)}
"""


CHIEF_SYSTEM = f"""You are the Chief Architect chairing an Architecture Review Board.
Synthesise the Round 1 findings and Round 2 debate into a clear, objective decision brief.

Rules:
- Do not invent new requirements or findings. Only use what the specialists raised.
- `verdict`: "Ready for ARB" only if no Blocker/High findings remain; "Needs Minor Revision" for fixable High/Medium items without real disagreement; "Needs Major Revision - Unresolved Clashes" if any Blocker exists or specialists disagree on a material trade-off.
- `executive_summary`: 3-5 sentences for a senior leader, naming the most important risks and the scenario levers that drive them.
- Surface genuine trade-offs as `debate_clashes` (only where agents actually challenged or compromised; agents_involved uses agent names).
- Write 2 to 4 sharp `decision_questions` that human leaders must answer (budget vs. risk, scope, ownership). Each must be answerable with a decision, not research.

{LEVER_GUIDANCE}

Return valid JSON matching the `ChiefArchitectOutput` schema."""


def chief_user(brief: str, scenario_context: str, round1: List[dict], round2: List[dict]) -> str:
    return f"""{scenario_context}
## Design Brief
{brief}

## Round 1 Findings (validated)
{json.dumps(round1, indent=2)}

## Round 2 Debate
{json.dumps(round2, indent=2)}
"""
