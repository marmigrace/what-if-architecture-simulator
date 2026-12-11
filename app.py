"""Streamlit UI for the Multi-Agent "What-If" Architecture Simulator."""

from __future__ import annotations

import asyncio
import hashlib
from datetime import datetime
from pathlib import Path

import streamlit as st
from dotenv import load_dotenv

load_dotenv()

from diffing import diff_runs  # noqa: E402
from llm import resolve_llm_config  # noqa: E402
from models import (  # noqa: E402
    AGENTS,
    AVAILABILITY_OPTIONS,
    BUDGET_OPTIONS,
    SENSITIVITY_OPTIONS,
    SEVERITY_ORDER,
    SimulationResult,
)
from orchestrator import MAX_FINDINGS, extract_rule_ids, get_default_backend, run_simulation  # noqa: E402
from report import to_markdown  # noqa: E402

ROOT = Path(__file__).parent
SAMPLES = {
    "brief_payment_api.md": ROOT / "samples" / "brief_payment_api.md",
    "brief_internal_portal.md": ROOT / "samples" / "brief_internal_portal.md",
}
CUSTOM = "Custom"
PHASES = ["Round 1", "Round 2", "Synthesis"]
PHASE_LABELS = {
    "Round 1": "Round 1: Specialist Reviews",
    "Round 2": "Round 2: Cross-Examination",
    "Synthesis": "Synthesising Trade-Offs",
}
SEV_ICON = {"Blocker": "🛑", "High": "🔴", "Medium": "🟠", "Low": "🟢"}
STANCE_ICON = {"Challenge": "⚔️", "Concede": "🤝", "Propose Compromise": "⚖️"}
STATUS_ICON = {"pending": "▫️", "running": "⏳", "ok": "✅", "failed": "❌", "skipped": "⏭️"}
VERDICT_STYLE = {
    "Ready for ARB": ("#1a7f37", "✅"),
    "Needs Minor Revision": ("#9a6700", "⚠️"),
    "Needs Major Revision - Unresolved Clashes": ("#cf222e", "🛑"),
}

st.set_page_config(page_title="What-If Architecture Simulator", page_icon="🏛️", layout="wide")


# ---------------------------------------------------------------------------
# State
# ---------------------------------------------------------------------------
def _init_state() -> None:
    ss = st.session_state
    ss.setdefault("sample_choice", "brief_payment_api.md")
    ss.setdefault("brief_text", SAMPLES["brief_payment_api.md"].read_text(encoding="utf-8"))
    ss.setdefault("history", [])  # list of run records (dicts)


def _on_sample_change() -> None:
    choice = st.session_state.sample_choice
    if choice in SAMPLES:
        st.session_state.brief_text = SAMPLES[choice].read_text(encoding="utf-8")


def _short(levers: dict) -> str:
    return " / ".join(levers[k].split(" ")[0] for k in ("availability", "sensitivity", "budget"))


_init_state()

# ---------------------------------------------------------------------------
# Sidebar
# ---------------------------------------------------------------------------
config = resolve_llm_config()
with st.sidebar:
    st.header("🎛️ What-If Control Panel")
    st.selectbox("Sample brief", [*SAMPLES, CUSTOM], key="sample_choice", on_change=_on_sample_change)
    availability = st.radio("Availability Target", AVAILABILITY_OPTIONS, index=1)
    sensitivity = st.radio("Data Sensitivity", SENSITIVITY_OPTIONS, index=2)
    budget = st.radio("Budget Posture", BUDGET_OPTIONS, index=0)

    with st.expander("📚 Custom guardrails (optional)"):
        st.caption("Upload a Markdown file per discipline to replace the built-in rules. Rule IDs like `SEC-01` are parsed from the file.")
        guardrail_overrides: dict[str, str] = {}
        for agent in AGENTS:
            up = st.file_uploader(f"{agent} guardrails", type=["md", "txt"], key=f"gr_{agent}")
            if up is not None:
                text = up.getvalue().decode("utf-8", errors="replace")
                ids = extract_rule_ids(text)
                if ids:
                    guardrail_overrides[agent] = text
                    st.caption(f"✓ {len(ids)} rule IDs: {', '.join(sorted(ids))}")
                else:
                    st.warning(f"No rule IDs found in {up.name}; using built-in {agent} guardrails.")

    st.divider()
    if config.is_configured:
        force_demo = st.toggle("Force demo mode (offline)", value=False)
        if force_demo:
            st.caption("Mode: **demo** (offline rules)")
        else:
            st.caption(f"Mode: **live** · `{config.model}` @ `{config.base_url}`")
    else:
        force_demo = True
        st.info("Demo mode: no `OPENAI_API_KEY` / `GITHUB_TOKEN` found. Outputs come from offline rules.")
    run_clicked = st.button("▶️ Run Architecture Simulation", type="primary", use_container_width=True)

    if st.session_state.history:
        if st.button("🗑️ Clear run history", use_container_width=True):
            st.session_state.history = []
            st.rerun()

levers = {"availability": availability, "sensitivity": sensitivity, "budget": budget}

# ---------------------------------------------------------------------------
# Main: brief + run
# ---------------------------------------------------------------------------
st.title("🏛️ Multi-Agent “What-If” Architecture Simulator")
st.caption("Security · FinOps · Reliability debate your design brief, then a Chief Architect synthesises the trade-offs.")

st.text_area("1-page design brief (Markdown)", key="brief_text", height=280)


def _render_progress(placeholder, state: dict, active: str) -> None:
    steps = " → ".join(f"**{PHASE_LABELS[p]}**" if p == active else PHASE_LABELS[p] for p in PHASES)
    rows = ["| Agent | " + " | ".join(PHASES) + " |", "|---|---|---|---|"]
    for agent in [*AGENTS, "Chief Architect"]:
        cells = []
        for p in PHASES:
            status, detail = state.get((p, agent), ("pending", ""))
            if agent == "Chief Architect" and p != "Synthesis" or agent != "Chief Architect" and p == "Synthesis":
                cells.append("")
            else:
                cells.append(f"{STATUS_ICON[status]} {detail}".strip())
        rows.append(f"| {agent} | " + " | ".join(cells) + " |")
    placeholder.markdown(steps + "\n\n" + "\n".join(rows))


if run_clicked:
    brief = st.session_state.brief_text.strip()
    if not brief:
        st.error("Please provide a design brief.")
    else:
        backend = get_default_backend(force_demo=force_demo)
        progress_state: dict = {}
        active = {"phase": "Round 1"}
        with st.status("Running architecture simulation…", expanded=True) as status_box:
            placeholder = st.empty()
            _render_progress(placeholder, progress_state, active["phase"])

            def on_event(phase: str, agent: str, status: str, detail: str) -> None:
                active["phase"] = phase
                progress_state[(phase, agent)] = (status, detail[:80])
                _render_progress(placeholder, progress_state, phase)

            try:
                result = asyncio.run(
                    run_simulation(brief, levers, guardrails=guardrail_overrides, backend=backend, on_event=on_event)
                )
            except Exception as exc:  # noqa: BLE001
                status_box.update(label="Simulation failed", state="error", expanded=True)
                st.error(f"{type(exc).__name__}: {exc}")
                st.stop()
            label = "Simulation complete" + (" (incomplete review)" if result.incomplete_review else "")
            status_box.update(label=label, state="complete", expanded=False)

        history = st.session_state.history
        brief_name = st.session_state.sample_choice
        history.append(
            {
                "id": len(history) + 1,
                "time": datetime.now().strftime("%H:%M:%S"),
                "brief_name": brief_name,
                "brief_hash": hashlib.sha256(brief.encode()).hexdigest()[:10],
                "label": f"#{len(history) + 1} · {brief_name} · {_short(levers)} · {datetime.now():%H:%M:%S}",
                "result": result,
            }
        )

# ---------------------------------------------------------------------------
# Results
# ---------------------------------------------------------------------------
history = st.session_state.history
if not history:
    st.info("Set the What-If levers in the sidebar and click **Run Architecture Simulation**.")
    st.stop()

current = history[-1]
result: SimulationResult = current["result"]
if result.levers != levers:
    st.caption(f"ℹ️ Showing run {current['label']}. Levers have changed since — re-run to simulate the new scenario.")

tab_exec, tab_debate, tab_findings, tab_diff = st.tabs(
    ["📋 Executive Summary", "⚔️ Debate & Clashes", "🔎 Specialist Findings", "🔀 Scenario Diff"]
)

# ---- Executive Summary ------------------------------------------------------
with tab_exec:
    color, icon = VERDICT_STYLE[result.verdict]
    st.markdown(
        f"<div style='display:inline-block;padding:0.5rem 1rem;border-radius:0.5rem;background:{color};"
        f"color:white;font-weight:700;font-size:1.2rem'>{icon} {result.verdict}</div>",
        unsafe_allow_html=True,
    )
    st.caption(
        f"Scenario: {result.levers['availability']} · {result.levers['sensitivity']} · {result.levers['budget']}"
        f"  |  Mode: {result.mode} ({result.model})"
    )
    st.caption(f"Verdict floor: **{result.verdict_floor}** — {result.verdict_rationale}")
    if result.incomplete_review or result.agent_errors:
        st.warning(
            "Incomplete review — the following calls failed: "
            + "; ".join(f"**{a}**: {e}" for a, e in result.agent_errors.items())
        )

    sev_counts = {s: sum(f.severity == s for f in result.specialist_findings) for s in SEVERITY_ORDER}
    cols = st.columns(5)
    for col, (s, n) in zip(cols, sev_counts.items()):
        col.metric(f"{SEV_ICON[s]} {s}", n)
    cols[4].metric("⚔️ Clashes", len(result.debate_clashes))

    st.subheader("Executive summary")
    st.write(result.executive_summary)

    st.subheader("Top trade-offs")
    if result.debate_clashes:
        for c in result.debate_clashes[:3]:
            st.markdown(f"- **{c.topic}** ({' vs '.join(c.agents_involved)}) → _{c.proposed_compromise}_")
    else:
        st.markdown("_No material trade-offs surfaced._")

    st.subheader("Open decision questions")
    for i, q in enumerate(result.decision_questions, 1):
        st.markdown(f"{i}. {q}")

    d1, d2 = st.columns(2)
    d1.download_button(
        "⬇️ Download report (Markdown)",
        to_markdown(result, current["brief_name"]),
        file_name=f"simulation_run{current['id']}.md",
        mime="text/markdown",
        use_container_width=True,
    )
    d2.download_button(
        "⬇️ Download raw result (JSON)",
        result.model_dump_json(indent=2),
        file_name=f"simulation_run{current['id']}.json",
        mime="application/json",
        use_container_width=True,
    )

    with st.expander("📈 Run telemetry"):
        st.dataframe(
            [m.model_dump() for m in result.metrics], use_container_width=True, hide_index=True
        )
        tokens = sum(m.prompt_tokens + m.completion_tokens for m in result.metrics)
        st.caption(f"Total tokens: {tokens:,}")

# ---- Debate & Clashes -------------------------------------------------------
with tab_debate:
    st.subheader("Clashes synthesised by the Chief Architect")
    if not result.debate_clashes:
        st.success("No unresolved clashes between specialists.")
    for i in range(0, len(result.debate_clashes), 2):
        cols = st.columns(2)
        for col, c in zip(cols, result.debate_clashes[i : i + 2]):
            with col.container(border=True):
                st.markdown(f"#### {c.topic}")
                st.caption(" ⚔️ ".join(c.agents_involved))
                st.markdown(f"**Tension:** {c.summary_of_tension}")
                st.markdown(f"**Proposed compromise:** {c.proposed_compromise}")

    st.subheader("Round 2 transcript")
    cols = st.columns(3)
    for col, agent in zip(cols, AGENTS):
        with col:
            st.markdown(f"**{agent}**")
            note = result.round2_notes.get(agent)
            if note:
                st.caption(note)
            for r in [r for r in result.round2_responses if r.agent == agent]:
                with st.container(border=True):
                    st.markdown(f"{STANCE_ICON[r.stance]} **{r.stance}** → {r.target_agent}")
                    st.markdown(f"_{r.topic}_")
                    st.write(r.argument)
                    if r.proposed_compromise and r.proposed_compromise.lower() != "none":
                        st.markdown(f"**Compromise:** {r.proposed_compromise}")

# ---- Specialist Findings ----------------------------------------------------
with tab_findings:
    f1, f2, f3 = st.columns([2, 2, 1])
    agents_sel = f1.multiselect("Agent", AGENTS, default=AGENTS)
    sev_sel = f2.multiselect("Severity", list(SEVERITY_ORDER), default=list(SEVERITY_ORDER))
    ungrounded_only = f3.checkbox("Ungrounded only")
    filtered = [
        f
        for f in result.specialist_findings
        if f.agent in agents_sel and f.severity in sev_sel and (not ungrounded_only or not f.grounded)
    ]
    st.dataframe(
        [
            {
                "agent": f.agent,
                "rule_id": f.rule_id,
                "severity": f"{SEV_ICON[f.severity]} {f.severity}",
                "finding": f.finding,
                "recommendation": f.recommendation,
                "grounding": f.grounding_note or ("✓" if f.grounded else "ungrounded"),
            }
            for f in filtered
        ],
        use_container_width=True,
        hide_index=True,
    )
    cols = st.columns(3)
    for col, agent in zip(cols, AGENTS):
        with col:
            st.markdown(f"### {agent}")
            if agent in result.agent_errors:
                st.error(f"Review failed: {result.agent_errors[agent]}")
                continue
            items = [f for f in filtered if f.agent == agent]
            if not items:
                st.caption("No findings match the filters.")
            for f in items:
                with st.container(border=True):
                    st.markdown(f"{SEV_ICON[f.severity]} **{f.rule_id}** · {f.severity}")
                    if f.grounding_note:
                        st.caption(f"⚠️ {f.grounding_note}")
                    st.write(f.finding)
                    st.markdown(f"**→** {f.recommendation}")

# ---- Scenario Diff ------------------------------------------------------------
with tab_diff:
    if len(history) < 2:
        st.info("Run the simulation again with a flipped What-If lever to see a scenario diff.")
    else:
        earlier = history[:-1]
        labels = [h["label"] for h in earlier]
        base_label = st.selectbox(
            "Baseline run (pin any earlier run)", labels, index=len(labels) - 1, key="baseline_label"
        )
        baseline = next(h for h in earlier if h["label"] == base_label)
        st.caption(f"Comparing **{current['label']}** against baseline **{baseline['label']}**")
        if baseline["brief_hash"] != current["brief_hash"]:
            st.warning("The brief text differs between these runs — changes are not caused by levers alone.")

        d = diff_runs(result, baseline["result"])

        if d.lever_changes:
            st.markdown(
                "**Lever changes:** "
                + "; ".join(f"{k}: `{a}` → `{b}`" for k, (a, b) in d.lever_changes.items())
            )
        else:
            st.markdown("**Lever changes:** none")

        shift = d.verdict_shift
        v1, v2, v3, v4 = st.columns(4)
        v1.metric("Verdict", d.verdict_after.split(" - ")[0], delta=None if not shift else shift,
                  delta_color="inverse" if shift == "worse" else "normal")
        v2.metric("🛑 New blockers", len(d.new_blockers))
        v3.metric("✅ Resolved blockers", len(d.resolved_blockers))
        v4.metric("↕️ Severity changes", len(d.severity_changes))
        if shift:
            st.markdown(f"Verdict shifted **{shift}**: `{d.verdict_before}` → `{d.verdict_after}`")

        def _list(title: str, items, kind: str, cap_note: bool = False) -> None:
            st.markdown(f"#### {title}")
            if not items:
                st.caption("None")
            for f in items:
                text = f"**{f.agent} · {f.rule_id}** ({f.severity}) — {f.finding}"
                if cap_note and sum(x.agent == f.agent for x in result.specialist_findings) >= MAX_FINDINGS:
                    text += f" _(possibly displaced by the {MAX_FINDINGS}-findings-per-agent cap)_"
                getattr(st, kind)(text)

        c1, c2 = st.columns(2)
        with c1:
            _list("🛑 Newly added blockers", d.new_blockers, "error")
            _list("➕ Added findings", [f for f in d.added if f.severity != "Blocker"], "warning")
        with c2:
            _list("✅ Resolved blockers", d.resolved_blockers, "success", cap_note=True)
            _list("➖ Removed findings", [f for f in d.removed if f.severity != "Blocker"], "info", cap_note=True)

        st.markdown("#### ↕️ Severity changes")
        if not d.severity_changes:
            st.caption("None")
        for ch in d.severity_changes:
            arrow = "⬆️ escalated" if ch.escalated else "⬇️ de-escalated"
            st.markdown(f"- **{ch.key[0]} · {ch.key[1]}**: {ch.before} → {ch.after} ({arrow})")

        with st.expander(
            f"Unmatched / fuzzy: UNGROUNDED observations "
            f"({len(d.ungrounded_baseline)} baseline, {len(d.ungrounded_current)} current)"
        ):
            st.caption("Ungrounded findings have no stable rule ID, so they cannot be matched across runs.")
            u1, u2 = st.columns(2)
            with u1:
                st.markdown("**Baseline**")
                for f in d.ungrounded_baseline:
                    st.markdown(f"- {f.agent} ({f.severity}): {f.finding}")
            with u2:
                st.markdown("**Current**")
                for f in d.ungrounded_current:
                    st.markdown(f"- {f.agent} ({f.severity}): {f.finding}")
