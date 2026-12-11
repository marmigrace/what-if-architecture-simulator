from pathlib import Path

import pytest

from demo import DemoBackend
from diffing import diff_runs
from llm import CallOutcome
from models import (
    ChiefArchitectOutput,
    DebateResponse,
    Finding,
    Round1Output,
    Round2Output,
    SimulationResult,
    ValidatedFinding,
)
from orchestrator import (
    SimulationError,
    compute_verdict_floor,
    extract_rule_ids,
    load_guardrails,
    run_simulation,
    select_contested,
    validate_round1,
    validate_round2,
)
from report import to_markdown

SAMPLES = Path(__file__).resolve().parent.parent / "samples"
PAYMENT = (SAMPLES / "brief_payment_api.md").read_text()
PORTAL = (SAMPLES / "brief_internal_portal.md").read_text()
BASE_LEVERS = {
    "availability": "High (Zone-Redundant)",
    "sensitivity": "Regulated / Financial",
    "budget": "Lean / MVP",
}


def vf(agent, rule_id, severity, grounded=True):
    return ValidatedFinding(
        agent=agent, rule_id=rule_id, severity=severity, finding="f", recommendation="r", grounded=grounded
    )


def result_with(findings, verdict="Needs Minor Revision", levers=None):
    return SimulationResult(
        verdict=verdict,
        executive_summary="",
        specialist_findings=findings,
        debate_clashes=[],
        decision_questions=[],
        levers=levers or BASE_LEVERS,
    )


# ---------------------------------------------------------------------------
# Grounding
# ---------------------------------------------------------------------------
def test_builtin_guardrails_expose_six_rule_ids_each():
    g = load_guardrails()
    assert extract_rule_ids(g["Security"]) == {f"SEC-0{i}" for i in range(1, 7)}
    assert extract_rule_ids(g["FinOps"]) == {f"FIN-0{i}" for i in range(1, 7)}
    assert extract_rule_ids(g["Reliability"]) == {f"REL-0{i}" for i in range(1, 7)}


def test_validate_round1_rewrites_unknown_and_foreign_rule_ids():
    out = Round1Output(
        agent="Security",
        findings=[
            Finding(agent="Security", rule_id="sec-02", severity="High", finding="a", recommendation="b"),
            Finding(agent="Security", rule_id="SEC-09", severity="Blocker", finding="a", recommendation="b"),
            Finding(agent="FinOps", rule_id="FIN-01", severity="Low", finding="a", recommendation="b"),
            Finding(agent="Security", rule_id="UNGROUNDED_OBSERVATION", severity="Medium", finding="a", recommendation="b"),
        ],
    )
    res = validate_round1(out, "Security", {"SEC-01", "SEC-02"})
    by_sev = {f.severity: f for f in res}
    assert by_sev["High"].rule_id == "SEC-02" and by_sev["High"].grounded
    assert by_sev["Blocker"].rule_id == "UNGROUNDED_OBSERVATION"
    assert by_sev["Blocker"].original_rule_id == "SEC-09" and by_sev["Blocker"].grounding_note
    assert by_sev["Low"].rule_id == "UNGROUNDED_OBSERVATION" and by_sev["Low"].agent == "Security"
    assert by_sev["Medium"].original_rule_id is None and not by_sev["Medium"].grounded


def test_validate_round1_keeps_five_most_severe():
    sevs = ["Low", "Low", "Medium", "Blocker", "High", "Medium", "Low"]
    out = Round1Output(
        agent="FinOps",
        findings=[Finding(agent="FinOps", rule_id="FIN-01", severity=s, finding="a", recommendation="b") for s in sevs],
    )
    res = validate_round1(out, "FinOps", {"FIN-01"})
    assert [f.severity for f in res] == ["Blocker", "High", "Medium", "Medium", "Low"]


# ---------------------------------------------------------------------------
# Round 2
# ---------------------------------------------------------------------------
def test_select_contested_excludes_own_and_falls_back_to_medium():
    by_agent = {
        "Security": [vf("Security", "SEC-01", "Blocker")],
        "FinOps": [vf("FinOps", "FIN-02", "Medium")],
        "Reliability": [vf("Reliability", "REL-05", "Low")],
    }
    contested, tier = select_contested("Security", by_agent)
    assert [f.rule_id for f in contested] == ["FIN-02"] and tier.startswith("Medium")
    contested, tier = select_contested("FinOps", by_agent)
    assert [f.rule_id for f in contested] == ["SEC-01"] and tier == "Blocker/High"
    by_agent["Security"] = [vf("Security", "SEC-06", "Low")]
    by_agent["FinOps"] = [vf("FinOps", "FIN-02", "Low")]
    assert select_contested("Reliability", by_agent) == ([], "No contested points")


def test_validate_round2_drops_self_and_unknown_targets():
    def resp(target):
        return DebateResponse(
            agent="Reliability", target_agent=target, topic="t", stance="Challenge", argument="a", proposed_compromise="c"
        )

    out = Round2Output(agent="FinOps", responses=[resp("FinOps"), resp("Security"), resp("Reliability")])
    res = validate_round2(out, "FinOps", {"Security"})
    assert len(res) == 1 and res[0].target_agent == "Security" and res[0].agent == "FinOps"


# ---------------------------------------------------------------------------
# Verdict floor
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    "sevs,incomplete,expected",
    [
        (["Blocker", "Low"], False, "Needs Major Revision - Unresolved Clashes"),
        (["High", "Medium"], False, "Needs Minor Revision"),
        (["Medium", "Low"], False, "Ready for ARB"),
        (["Low"], True, "Needs Minor Revision"),
    ],
)
def test_verdict_floor(sevs, incomplete, expected):
    floor, _ = compute_verdict_floor([vf("Security", "SEC-01", s) for s in sevs], incomplete)
    assert floor == expected


class ScriptedBackend(DemoBackend):
    """Demo backend whose Chief Architect is optimistic, and which can fail chosen calls."""

    def __init__(self, fail=()):
        super().__init__(latency=0)
        self.fail = set(fail)

    async def complete(self, *, phase, agent, system, user, schema, context):
        if (phase, agent) in self.fail:
            raise RuntimeError("boom")
        if schema is ChiefArchitectOutput:
            return CallOutcome(
                ChiefArchitectOutput(
                    verdict="Ready for ARB", executive_summary="All good", debate_clashes=[], decision_questions=["q"]
                ),
                "strict",
            )
        return await super().complete(phase=phase, agent=agent, system=system, user=user, schema=schema, context=context)


async def test_llm_verdict_cannot_be_more_lenient_than_floor():
    res = await run_simulation(PAYMENT, BASE_LEVERS, backend=ScriptedBackend())
    assert res.llm_verdict == "Ready for ARB"
    assert res.verdict == "Needs Major Revision - Unresolved Clashes"
    assert "raised to the floor" in res.verdict_rationale


# ---------------------------------------------------------------------------
# Failure handling
# ---------------------------------------------------------------------------
async def test_failed_agent_degrades_gracefully():
    events = []
    res = await run_simulation(
        PAYMENT,
        BASE_LEVERS,
        backend=ScriptedBackend(fail={("Round 1", "Security")}),
        on_event=lambda *e: events.append(e),
    )
    assert res.incomplete_review and "Security" in res.agent_errors
    assert not any(f.agent == "Security" for f in res.specialist_findings)
    assert res.round2_notes["Security"].startswith("Skipped")
    assert ("Round 1", "Security", "failed", "RuntimeError: boom") in events
    assert all(r.target_agent != "Security" for r in res.round2_responses)


async def test_all_specialists_failing_raises_without_synthesis():
    fail = {("Round 1", a) for a in ("Security", "FinOps", "Reliability")}
    events = []
    with pytest.raises(SimulationError, match="All specialist reviews failed"):
        await run_simulation(PAYMENT, BASE_LEVERS, backend=ScriptedBackend(fail=fail), on_event=lambda *e: events.append(e))
    assert not any(e[0] == "Synthesis" for e in events)


async def test_chief_failure_uses_deterministic_synthesis():
    res = await run_simulation(PAYMENT, BASE_LEVERS, backend=ScriptedBackend(fail={("Synthesis", "Chief Architect")}))
    assert "Chief Architect" in res.agent_errors
    assert res.executive_summary and 2 <= len(res.decision_questions) <= 4


# ---------------------------------------------------------------------------
# Diff
# ---------------------------------------------------------------------------
def test_diff_matches_by_agent_and_rule_id():
    baseline = result_with(
        [
            vf("Security", "SEC-01", "Blocker"),
            vf("Reliability", "REL-01", "Blocker"),
            vf("FinOps", "FIN-02", "Medium"),
            vf("FinOps", "UNGROUNDED_OBSERVATION", "High", grounded=False),
        ],
        verdict="Needs Minor Revision",
    )
    current = result_with(
        [
            vf("Security", "SEC-01", "Blocker"),
            vf("Reliability", "REL-01", "High"),
            vf("Reliability", "REL-03", "Blocker"),
            vf("FinOps", "UNGROUNDED_OBSERVATION", "High", grounded=False),
        ],
        verdict="Needs Major Revision - Unresolved Clashes",
        levers={**BASE_LEVERS, "availability": "Critical (Multi-Region)"},
    )
    d = diff_runs(current, baseline)
    assert [f.rule_id for f in d.new_blockers] == ["REL-03"]
    assert [f.rule_id for f in d.resolved_blockers] == ["REL-01"]
    assert [(c.key, c.before, c.after, c.escalated) for c in d.severity_changes] == [
        (("Reliability", "REL-01"), "Blocker", "High", False)
    ]
    assert [f.rule_id for f in d.removed] == ["FIN-02"]
    assert len(d.ungrounded_current) == 1 and len(d.ungrounded_baseline) == 1
    assert d.verdict_shift == "worse"
    assert d.lever_changes == {"availability": ("High (Zone-Redundant)", "Critical (Multi-Region)")}


# ---------------------------------------------------------------------------
# End-to-end (demo mode)
# ---------------------------------------------------------------------------
async def test_demo_flip_to_multi_region_adds_blockers_and_clashes():
    before = await run_simulation(PAYMENT, BASE_LEVERS, backend=DemoBackend(latency=0))
    after = await run_simulation(
        PAYMENT, {**BASE_LEVERS, "availability": "Critical (Multi-Region)"}, backend=DemoBackend(latency=0)
    )
    d = diff_runs(after, before)
    assert {f.rule_id for f in d.new_blockers} == {"REL-03", "FIN-03"}
    assert any(c.topic.startswith("FIN-03") for c in after.debate_clashes)
    assert after.mode == "demo" and len(after.metrics) == 7


async def test_demo_portal_sensitivity_flip_changes_verdict():
    internal = {"availability": "Standard (Single-Zone)", "sensitivity": "Internal", "budget": "Lean / MVP"}
    ready = await run_simulation(PORTAL, internal, backend=DemoBackend(latency=0))
    pii = await run_simulation(PORTAL, {**internal, "sensitivity": "Customer PII"}, backend=DemoBackend(latency=0))
    assert ready.verdict == "Ready for ARB"
    assert ready.round2_notes["Reliability"] == "No contested points."
    assert "Medium" in ready.round2_notes["Security"]
    assert diff_runs(pii, ready).verdict_shift == "worse"


async def test_markdown_report_contains_key_sections():
    res = await run_simulation(PAYMENT, BASE_LEVERS, backend=DemoBackend(latency=0))
    md = to_markdown(res, "brief_payment_api.md")
    assert res.verdict in md and "## Decision Questions" in md and "| SEC-03 | Blocker |" in md
