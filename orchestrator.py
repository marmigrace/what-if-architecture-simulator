"""Async orchestration: Round 1 -> Round 2 -> Chief Architect synthesis."""

from __future__ import annotations

import asyncio
import re
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

import prompts
from llm import LLMBackend, OpenAIBackend, resolve_llm_config
from models import (
    AGENTS,
    SEVERITY_ORDER,
    UNGROUNDED,
    VERDICT_ORDER,
    CallMetric,
    ChiefArchitectOutput,
    DebateClash,
    DebateResponse,
    Round1Output,
    Round2Output,
    SimulationResult,
    ValidatedFinding,
)

ROOT = Path(__file__).parent
GUARDRAIL_FILES = {
    "Security": ROOT / "guardrails" / "guardrails_security.md",
    "FinOps": ROOT / "guardrails" / "guardrails_finops.md",
    "Reliability": ROOT / "guardrails" / "guardrails_reliability.md",
}
MAX_FINDINGS = 5
MAX_RESPONSES = 3
RULE_ID_PATTERN = re.compile(r"\b([A-Z]{2,6}-\d{1,3})\b")

EventCallback = Callable[[str, str, str, str], None]  # phase, agent, status, detail


class SimulationError(RuntimeError):
    """Raised when no useful result can be produced (e.g. every specialist failed)."""


# ---------------------------------------------------------------------------
# Guardrails & grounding
# ---------------------------------------------------------------------------
def load_guardrails(overrides: Optional[Dict[str, str]] = None) -> Dict[str, str]:
    overrides = overrides or {}
    return {a: overrides.get(a) or GUARDRAIL_FILES[a].read_text(encoding="utf-8") for a in AGENTS}


def extract_rule_ids(guardrail_text: str) -> set[str]:
    return set(RULE_ID_PATTERN.findall(guardrail_text))


def validate_round1(output: Round1Output, agent: str, allowed_ids: set[str]) -> List[ValidatedFinding]:
    validated: List[ValidatedFinding] = []
    for f in output.findings:
        data = f.model_dump()
        data["agent"] = agent
        rid = f.rule_id.strip().upper()
        if rid == UNGROUNDED:
            vf = ValidatedFinding(**{**data, "rule_id": UNGROUNDED}, grounded=False)
        elif rid in allowed_ids:
            vf = ValidatedFinding(**{**data, "rule_id": rid})
        else:
            vf = ValidatedFinding(
                **{**data, "rule_id": UNGROUNDED},
                grounded=False,
                original_rule_id=f.rule_id,
                grounding_note=f"Cited rule '{f.rule_id}' which is not in the {agent} guardrails.",
            )
        validated.append(vf)
    validated.sort(key=lambda x: SEVERITY_ORDER[x.severity])
    return validated[:MAX_FINDINGS]


# ---------------------------------------------------------------------------
# Round 2 selection & validation
# ---------------------------------------------------------------------------
def select_contested(
    agent: str, findings_by_agent: Dict[str, List[ValidatedFinding]]
) -> Tuple[List[ValidatedFinding], str]:
    """Other agents' Blocker/High findings; falls back to Medium; else empty."""
    others = [f for a, fs in findings_by_agent.items() if a != agent for f in fs]
    top = [f for f in others if f.severity in ("Blocker", "High")]
    if top:
        return top, "Blocker/High"
    medium = [f for f in others if f.severity == "Medium"]
    if medium:
        return medium, "Medium (no Blocker/High raised by other agents)"
    return [], "No contested points"


def validate_round2(output: Round2Output, agent: str, allowed_targets: set[str]) -> List[DebateResponse]:
    valid = []
    for r in output.responses:
        if r.target_agent == agent or r.target_agent not in allowed_targets:
            continue
        valid.append(r.model_copy(update={"agent": agent}))
    return valid[:MAX_RESPONSES]


def _compact(f: ValidatedFinding) -> dict:
    return {
        "agent": f.agent,
        "rule_id": f.rule_id,
        "severity": f.severity,
        "finding": f.finding,
        "recommendation": f.recommendation,
    }


# ---------------------------------------------------------------------------
# Verdict
# ---------------------------------------------------------------------------
def stricter(a: str, b: str) -> str:
    return a if VERDICT_ORDER.index(a) >= VERDICT_ORDER.index(b) else b


def compute_verdict_floor(findings: List[ValidatedFinding], incomplete: bool) -> Tuple[str, str]:
    blockers = sum(f.severity == "Blocker" for f in findings)
    highs = sum(f.severity == "High" for f in findings)
    if blockers:
        return VERDICT_ORDER[2], f"{blockers} Blocker finding(s) force at least 'Needs Major Revision'."
    if highs:
        return VERDICT_ORDER[1], f"{highs} High finding(s) force at least 'Needs Minor Revision'."
    if incomplete:
        return VERDICT_ORDER[1], "Review incomplete (an agent failed) so the verdict cannot be 'Ready for ARB'."
    return VERDICT_ORDER[0], "No Blocker or High findings."


def deterministic_synthesis(
    findings: List[ValidatedFinding],
    responses: List[DebateResponse],
    levers: Dict[str, str],
    incomplete: bool,
) -> ChiefArchitectOutput:
    """Rule-based Chief Architect. Used in demo mode and when the synthesis call fails."""
    floor, _ = compute_verdict_floor(findings, incomplete)
    clashes: List[DebateClash] = []
    seen: set = set()
    for r in responses:
        if r.stance == "Concede":
            continue
        key = (frozenset({r.agent, r.target_agent}), r.topic.split(":")[0].strip())
        if key in seen:
            continue
        seen.add(key)
        clashes.append(
            DebateClash(
                topic=r.topic,
                agents_involved=[r.target_agent, r.agent],
                summary_of_tension=r.argument,
                proposed_compromise=r.proposed_compromise,
            )
        )
    verdict = floor
    if floor != VERDICT_ORDER[0] and any(r.stance == "Challenge" for r in responses):
        verdict = VERDICT_ORDER[2]

    blockers = [f for f in findings if f.severity == "Blocker"]
    highs = [f for f in findings if f.severity == "High"]
    summary = (
        f"Under the scenario {levers.get('availability')} / {levers.get('sensitivity')} / "
        f"{levers.get('budget')}, the specialists raised {len(findings)} finding(s): "
        f"{len(blockers)} Blocker and {len(highs)} High. "
    )
    if blockers:
        summary += "Top blockers: " + "; ".join(f"{b.rule_id} ({b.agent})" for b in blockers[:3]) + ". "
    if clashes:
        summary += f"The debate surfaced {len(clashes)} trade-off(s) requiring a leadership decision. "
    else:
        summary += "No material disagreement between specialists. "
    if incomplete:
        summary += "Note: at least one specialist review failed, so this assessment is incomplete."

    questions: List[str] = []
    for c in clashes[:3]:
        questions.append(
            f"{c.topic}: do we accept {c.agents_involved[1]}'s compromise ('{c.proposed_compromise}'), "
            f"or hold {c.agents_involved[0]}'s original recommendation?"
        )
    if blockers and len(questions) < 4:
        questions.append(f"Who owns remediation of the {len(blockers)} blocker(s), and by which date before ARB?")
    if len(questions) < 2:
        questions.append(
            f"Is the '{levers.get('availability')}' availability target confirmed by the business owner "
            f"given the '{levers.get('budget')}' budget posture?"
        )
    if len(questions) < 2:
        questions.append("Which residual Medium/Low risks are we explicitly accepting for go-live?")
    return ChiefArchitectOutput(
        verdict=verdict,
        executive_summary=summary.strip(),
        debate_clashes=clashes,
        decision_questions=questions[:4],
    )


# ---------------------------------------------------------------------------
# Backend selection
# ---------------------------------------------------------------------------
def get_default_backend(force_demo: bool = False) -> LLMBackend:
    from demo import DemoBackend

    config = resolve_llm_config()
    if force_demo or not config.is_configured:
        return DemoBackend()
    return OpenAIBackend(config)


# ---------------------------------------------------------------------------
# Main entry point
# ---------------------------------------------------------------------------
async def _timed_call(
    backend: LLMBackend,
    metrics: List[CallMetric],
    on_event: EventCallback,
    *,
    phase: str,
    agent: str,
    **kwargs: Any,
):
    on_event(phase, agent, "running", "")
    start = time.perf_counter()
    try:
        outcome = await backend.complete(phase=phase, agent=agent, **kwargs)
    except Exception as exc:  # noqa: BLE001 - degrade gracefully per agent
        err = f"{type(exc).__name__}: {exc}"
        metrics.append(
            CallMetric(phase=phase, agent=agent, status="failed", latency_s=time.perf_counter() - start, error=err)
        )
        on_event(phase, agent, "failed", err)
        return None
    latency = time.perf_counter() - start
    metrics.append(
        CallMetric(
            phase=phase,
            agent=agent,
            status="ok",
            mode=outcome.mode,
            latency_s=latency,
            prompt_tokens=outcome.prompt_tokens,
            completion_tokens=outcome.completion_tokens,
        )
    )
    on_event(phase, agent, "ok", f"{latency:.1f}s · {outcome.prompt_tokens + outcome.completion_tokens} tokens")
    return outcome.parsed


async def run_simulation(
    brief: str,
    levers: Dict[str, str],
    *,
    guardrails: Optional[Dict[str, str]] = None,
    backend: Optional[LLMBackend] = None,
    on_event: Optional[EventCallback] = None,
) -> SimulationResult:
    backend = backend or get_default_backend()
    on_event = on_event or (lambda *a: None)
    guardrail_text = load_guardrails(guardrails)
    allowed_ids = {a: extract_rule_ids(t) for a, t in guardrail_text.items()}
    scenario = prompts.format_scenario_context(levers)
    metrics: List[CallMetric] = []
    errors: Dict[str, str] = {}
    base_ctx = {"brief": brief, "levers": levers}

    # ---- Round 1: independent reviews -------------------------------------
    r1_outputs = await asyncio.gather(
        *[
            _timed_call(
                backend,
                metrics,
                on_event,
                phase="Round 1",
                agent=agent,
                system=prompts.round1_system(agent),
                user=prompts.round1_user(brief, scenario, guardrail_text[agent]),
                schema=Round1Output,
                context=base_ctx,
            )
            for agent in AGENTS
        ]
    )
    findings_by_agent: Dict[str, List[ValidatedFinding]] = {}
    for agent, out in zip(AGENTS, r1_outputs):
        if out is None:
            errors[agent] = next(m.error for m in metrics if m.agent == agent and m.phase == "Round 1")
            continue
        findings_by_agent[agent] = validate_round1(out, agent, allowed_ids[agent])
    if not findings_by_agent:
        raise SimulationError("All specialist reviews failed: " + "; ".join(f"{a}: {e}" for a, e in errors.items()))
    all_findings = [f for a in AGENTS for f in findings_by_agent.get(a, [])]
    incomplete = bool(errors)

    # ---- Round 2: cross-examination ---------------------------------------
    round2_notes: Dict[str, str] = {}
    r2_tasks = []
    r2_agents = []
    for agent in AGENTS:
        if agent not in findings_by_agent:
            round2_notes[agent] = "Skipped: Round 1 review failed."
            metrics.append(CallMetric(phase="Round 2", agent=agent, status="skipped"))
            on_event("Round 2", agent, "skipped", "Round 1 failed")
            continue
        contested, tier = select_contested(agent, findings_by_agent)
        if not contested:
            round2_notes[agent] = "No contested points."
            metrics.append(CallMetric(phase="Round 2", agent=agent, status="skipped"))
            on_event("Round 2", agent, "skipped", "No contested points")
            continue
        round2_notes[agent] = f"Debated {len(contested)} finding(s) at {tier} tier."
        others = sorted({f.agent for f in contested})
        r2_agents.append((agent, set(others)))
        r2_tasks.append(
            _timed_call(
                backend,
                metrics,
                on_event,
                phase="Round 2",
                agent=agent,
                system=prompts.round2_system(agent, others),
                user=prompts.round2_user(
                    scenario, [_compact(f) for f in contested], [_compact(f) for f in findings_by_agent[agent]]
                ),
                schema=Round2Output,
                context={**base_ctx, "contested": contested, "own": findings_by_agent[agent]},
            )
        )
    r2_outputs = await asyncio.gather(*r2_tasks)
    responses: List[DebateResponse] = []
    for (agent, targets), out in zip(r2_agents, r2_outputs):
        if out is None:
            round2_notes[agent] = "Failed: " + next(
                m.error for m in metrics if m.agent == agent and m.phase == "Round 2"
            )
            continue
        responses.extend(validate_round2(out, agent, targets))

    # ---- Synthesis ---------------------------------------------------------
    floor, floor_reason = compute_verdict_floor(all_findings, incomplete)
    chief = await _timed_call(
        backend,
        metrics,
        on_event,
        phase="Synthesis",
        agent="Chief Architect",
        system=prompts.CHIEF_SYSTEM,
        user=prompts.chief_user(
            brief, scenario, [_compact(f) for f in all_findings], [r.model_dump() for r in responses]
        ),
        schema=ChiefArchitectOutput,
        context={**base_ctx, "findings": all_findings, "responses": responses, "incomplete": incomplete},
    )
    if chief is None:
        errors["Chief Architect"] = metrics[-1].error or "unknown error"
        chief = deterministic_synthesis(all_findings, responses, levers, incomplete)
        on_event("Synthesis", "Chief Architect", "ok", "deterministic fallback used")

    final_verdict = stricter(chief.verdict, floor)
    rationale = floor_reason
    if final_verdict != chief.verdict:
        rationale += f" Chief Architect proposed '{chief.verdict}', raised to the floor."

    return SimulationResult(
        verdict=final_verdict,
        executive_summary=chief.executive_summary,
        specialist_findings=all_findings,
        debate_clashes=chief.debate_clashes,
        decision_questions=chief.decision_questions[:4],
        llm_verdict=chief.verdict,
        verdict_floor=floor,
        verdict_rationale=rationale,
        round2_responses=responses,
        round2_notes=round2_notes,
        agent_errors=errors,
        incomplete_review=incomplete,
        metrics=metrics,
        mode="demo" if backend.kind == "demo" else "live",
        model=backend.model,
        levers=dict(levers),
    )
