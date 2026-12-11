"""Scenario diff between two simulation runs.

Findings are matched by (agent, rule_id). UNGROUNDED_OBSERVATION findings cannot be
matched reliably across runs, so they are reported separately.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from models import SEVERITY_ORDER, UNGROUNDED, VERDICT_ORDER, SimulationResult, ValidatedFinding

Key = Tuple[str, str]


@dataclass
class SeverityChange:
    key: Key
    before: str
    after: str
    finding: ValidatedFinding

    @property
    def escalated(self) -> bool:
        return SEVERITY_ORDER[self.after] < SEVERITY_ORDER[self.before]


@dataclass
class ScenarioDiff:
    lever_changes: Dict[str, Tuple[str, str]]
    verdict_before: str
    verdict_after: str
    new_blockers: List[ValidatedFinding] = field(default_factory=list)
    resolved_blockers: List[ValidatedFinding] = field(default_factory=list)
    added: List[ValidatedFinding] = field(default_factory=list)
    removed: List[ValidatedFinding] = field(default_factory=list)
    severity_changes: List[SeverityChange] = field(default_factory=list)
    ungrounded_current: List[ValidatedFinding] = field(default_factory=list)
    ungrounded_baseline: List[ValidatedFinding] = field(default_factory=list)

    @property
    def verdict_shift(self) -> Optional[str]:
        if self.verdict_before == self.verdict_after:
            return None
        worse = VERDICT_ORDER.index(self.verdict_after) > VERDICT_ORDER.index(self.verdict_before)
        return "worse" if worse else "better"

    @property
    def is_empty(self) -> bool:
        return not (
            self.verdict_shift or self.new_blockers or self.resolved_blockers
            or self.added or self.removed or self.severity_changes
        )


def _index(findings: List[ValidatedFinding]) -> Tuple[Dict[Key, ValidatedFinding], List[ValidatedFinding]]:
    grounded: Dict[Key, ValidatedFinding] = {}
    ungrounded: List[ValidatedFinding] = []
    for f in findings:
        if f.rule_id == UNGROUNDED:
            ungrounded.append(f)
            continue
        key = (f.agent, f.rule_id)
        if key not in grounded or SEVERITY_ORDER[f.severity] < SEVERITY_ORDER[grounded[key].severity]:
            grounded[key] = f
    return grounded, ungrounded


def diff_runs(current: SimulationResult, baseline: SimulationResult) -> ScenarioDiff:
    cur, cur_ung = _index(current.specialist_findings)
    base, base_ung = _index(baseline.specialist_findings)

    lever_changes = {
        k: (baseline.levers.get(k, ""), current.levers.get(k, ""))
        for k in sorted(set(current.levers) | set(baseline.levers))
        if baseline.levers.get(k) != current.levers.get(k)
    }
    d = ScenarioDiff(
        lever_changes=lever_changes,
        verdict_before=baseline.verdict,
        verdict_after=current.verdict,
        ungrounded_current=cur_ung,
        ungrounded_baseline=base_ung,
    )
    for key, f in cur.items():
        b = base.get(key)
        if f.severity == "Blocker" and (b is None or b.severity != "Blocker"):
            d.new_blockers.append(f)
        if b is None:
            d.added.append(f)
        elif b.severity != f.severity:
            d.severity_changes.append(SeverityChange(key, b.severity, f.severity, f))
    for key, b in base.items():
        f = cur.get(key)
        if b.severity == "Blocker" and (f is None or f.severity != "Blocker"):
            d.resolved_blockers.append(b)
        if f is None:
            d.removed.append(b)
    return d
