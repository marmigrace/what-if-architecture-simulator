"""Pydantic data contracts.

LLM-facing models (Finding, Round1Output, DebateResponse, Round2Output, DebateClash,
ChiefArchitectOutput) intentionally avoid defaults and constraints so they can be used
with OpenAI strict structured outputs. Limits such as "max 5 findings" are enforced in
the orchestrator after parsing.
"""

from __future__ import annotations

from typing import Dict, List, Literal, Optional

from pydantic import BaseModel, Field

AgentName = Literal["Security", "FinOps", "Reliability"]
Severity = Literal["Blocker", "High", "Medium", "Low"]
Stance = Literal["Challenge", "Concede", "Propose Compromise"]
Verdict = Literal[
    "Ready for ARB",
    "Needs Minor Revision",
    "Needs Major Revision - Unresolved Clashes",
]

AGENTS: List[str] = ["Security", "FinOps", "Reliability"]
SEVERITY_ORDER: Dict[str, int] = {"Blocker": 0, "High": 1, "Medium": 2, "Low": 3}
VERDICT_ORDER: List[str] = [
    "Ready for ARB",
    "Needs Minor Revision",
    "Needs Major Revision - Unresolved Clashes",
]
UNGROUNDED = "UNGROUNDED_OBSERVATION"

AVAILABILITY_OPTIONS = ["Standard (Single-Zone)", "High (Zone-Redundant)", "Critical (Multi-Region)"]
SENSITIVITY_OPTIONS = ["Internal", "Customer PII", "Regulated / Financial"]
BUDGET_OPTIONS = ["Lean / MVP", "Balanced", "Enterprise"]


# ---------------------------------------------------------------------------
# LLM-facing schemas
# ---------------------------------------------------------------------------
class Finding(BaseModel):
    agent: AgentName
    rule_id: str  # e.g. "SEC-02" or "UNGROUNDED_OBSERVATION"
    severity: Severity
    finding: str
    recommendation: str


class Round1Output(BaseModel):
    agent: AgentName
    findings: List[Finding]  # max 5, enforced by orchestrator


class DebateResponse(BaseModel):
    agent: AgentName
    target_agent: AgentName
    topic: str
    stance: Stance
    argument: str
    proposed_compromise: str


class Round2Output(BaseModel):
    agent: AgentName
    responses: List[DebateResponse]  # max 3, enforced by orchestrator


class DebateClash(BaseModel):
    topic: str
    agents_involved: List[str]
    summary_of_tension: str
    proposed_compromise: str


class ChiefArchitectOutput(BaseModel):
    """What the Chief Architect LLM produces. Findings are attached deterministically."""

    verdict: Verdict
    executive_summary: str
    debate_clashes: List[DebateClash]
    decision_questions: List[str]


# ---------------------------------------------------------------------------
# App-side models (never sent to the LLM as a schema)
# ---------------------------------------------------------------------------
class ValidatedFinding(Finding):
    grounded: bool = True
    original_rule_id: Optional[str] = None
    grounding_note: Optional[str] = None


class CallMetric(BaseModel):
    phase: str  # "Round 1" | "Round 2" | "Synthesis"
    agent: str
    status: Literal["ok", "failed", "skipped"]
    mode: str = ""  # "strict" | "json_fallback" | "json_repair" | "demo" | "deterministic"
    latency_s: float = 0.0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    error: Optional[str] = None


class SimulationResult(BaseModel):
    verdict: Verdict
    executive_summary: str
    specialist_findings: List[ValidatedFinding]
    debate_clashes: List[DebateClash]
    decision_questions: List[str]

    # Provenance / transparency
    llm_verdict: Optional[Verdict] = None
    verdict_floor: Verdict = "Ready for ARB"
    verdict_rationale: str = ""
    round2_responses: List[DebateResponse] = Field(default_factory=list)
    round2_notes: Dict[str, str] = Field(default_factory=dict)
    agent_errors: Dict[str, str] = Field(default_factory=dict)
    incomplete_review: bool = False
    metrics: List[CallMetric] = Field(default_factory=list)
    mode: Literal["live", "demo"] = "demo"
    model: str = ""
    levers: Dict[str, str] = Field(default_factory=dict)
