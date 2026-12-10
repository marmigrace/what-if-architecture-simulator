"""Markdown export of a simulation result."""

from __future__ import annotations

from models import AGENTS, SimulationResult


def _cell(text: str) -> str:
    return text.replace("|", "\\|").replace("\n", " ")


def to_markdown(result: SimulationResult, brief_name: str = "Custom brief") -> str:
    lv = result.levers
    lines = [
        f"# Architecture Simulation Report — {brief_name}",
        "",
        f"**Verdict:** {result.verdict}  ",
        f"**Scenario:** {lv.get('availability')} · {lv.get('sensitivity')} · {lv.get('budget')}  ",
        f"**Mode:** {result.mode} ({result.model})",
        "",
        f"> {result.verdict_rationale}",
        "",
    ]
    if result.incomplete_review:
        lines += [f"> ⚠️ Incomplete review — failed: {', '.join(result.agent_errors)}", ""]
    lines += ["## Executive Summary", "", result.executive_summary, "", "## Decision Questions", ""]
    lines += [f"{i}. {q}" for i, q in enumerate(result.decision_questions, 1)]
    lines += ["", "## Debate Clashes", ""]
    if not result.debate_clashes:
        lines.append("_No material clashes._")
    for c in result.debate_clashes:
        lines += [
            f"### {c.topic}",
            f"- **Agents:** {', '.join(c.agents_involved)}",
            f"- **Tension:** {c.summary_of_tension}",
            f"- **Proposed compromise:** {c.proposed_compromise}",
            "",
        ]
    lines += ["", "## Specialist Findings", ""]
    for agent in AGENTS:
        fs = [f for f in result.specialist_findings if f.agent == agent]
        lines += [f"### {agent}", ""]
        if agent in result.agent_errors:
            lines += [f"_Review failed: {result.agent_errors[agent]}_", ""]
            continue
        if not fs:
            lines += ["_No findings._", ""]
            continue
        lines += ["| Rule | Severity | Finding | Recommendation |", "|---|---|---|---|"]
        for f in fs:
            rid = f.rule_id + (f" (cited {f.original_rule_id})" if f.original_rule_id else "")
            lines.append(f"| {rid} | {f.severity} | {_cell(f.finding)} | {_cell(f.recommendation)} |")
        lines.append("")
    return "\n".join(lines)
