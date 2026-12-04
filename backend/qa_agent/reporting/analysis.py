"""Report data gathering and shared analysis (executive summary, WCAG grouping, release verdict)."""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from sqlalchemy import select

from qa_agent.config import SEVERITY_ORDER
from qa_agent.db import repo
from qa_agent.db.models import App, FindingRow, Run, Step
from qa_agent.db.session import db_session
from qa_agent.reporting.findings import Finding

SEVERITIES = ["critical", "major", "minor", "trivial"]
REPORT_TITLES = {
    "bug": "QA Bug Report",
    "execution": "Test Execution Report",
    "a11y": "Accessibility Audit",
    "release": "Release Readiness",
}
WCAG_NAMES = {
    "1.1.1": "Non-text Content",
    "1.3.1": "Info and Relationships",
    "1.3.5": "Identify Input Purpose",
    "1.4.1": "Use of Color",
    "1.4.3": "Contrast (Minimum)",
    "1.4.4": "Resize Text",
    "1.4.10": "Reflow",
    "1.4.11": "Non-text Contrast",
    "1.4.12": "Text Spacing",
    "2.1.1": "Keyboard",
    "2.4.1": "Bypass Blocks",
    "2.4.2": "Page Titled",
    "2.4.4": "Link Purpose (In Context)",
    "2.4.6": "Headings and Labels",
    "2.4.7": "Focus Visible",
    "2.5.3": "Label in Name",
    "3.1.1": "Language of Page",
    "3.3.1": "Error Identification",
    "3.3.2": "Labels or Instructions",
    "4.1.1": "Parsing",
    "4.1.2": "Name, Role, Value",
}


@dataclass
class ReportData:
    run: dict[str, Any]
    app: dict[str, Any]
    findings: list[Finding]
    dismissed: int
    steps: list[dict[str, Any]]
    run_dir: Path
    generated_at: float = field(default_factory=time.time)

    # ------------------------------------------------------------ derived

    @property
    def main_findings(self) -> list[Finding]:
        return [f for f in self.findings if not f.needs_review]

    @property
    def review_findings(self) -> list[Finding]:
        return [f for f in self.findings if f.needs_review]

    def by_severity(self, findings: list[Finding] | None = None) -> dict[str, list[Finding]]:
        out: dict[str, list[Finding]] = {s: [] for s in SEVERITIES}
        for f in findings if findings is not None else self.main_findings:
            out[f.severity].append(f)
        return out

    def counts(self) -> dict[str, int]:
        return {s: len(v) for s, v in self.by_severity(self.findings).items()}

    @property
    def screens(self) -> list[str]:
        seen: list[str] = []
        for st in self.steps:
            name = st.get("screen_name")
            if name and name not in seen:
                seen.append(name)
        return seen

    @property
    def duration_min(self) -> float:
        r = self.run
        if r.get("started_at") and r.get("finished_at"):
            return (r["finished_at"] - r["started_at"]) / 60
        return float((r.get("stats") or {}).get("minutes") or 0)

    @property
    def case_results(self) -> list[dict[str, Any]]:
        return list(self.run.get("case_results") or [])

    def case_counts(self) -> dict[str, int]:
        out = {"passed": 0, "failed": 0, "blocked": 0, "error": 0}
        for c in self.case_results:
            out[c.get("status", "error")] = out.get(c.get("status", "error"), 0) + 1
        return out

    def executive_summary(self) -> list[str]:
        c = self.counts()
        total = len(self.findings)
        bullets = []
        if total == 0:
            bullets.append("No bugs were found in the explored scope.")
        else:
            parts = [f"{c[s]} {s}" for s in SEVERITIES if c[s]]
            bullets.append(f"{total} issue{'s' if total != 1 else ''} found: {', '.join(parts)}.")
        worst = sorted(self.findings, key=lambda f: (-SEVERITY_ORDER[f.severity], -f.confidence))[:2]
        for f in worst:
            bullets.append(f"Most severe: [{f.severity}] {f.title}.")
        stats = self.run.get("stats") or {}
        bullets.append(
            f"Coverage: {len(self.screens)} screens, {stats.get('steps', len(self.steps))} steps in "
            f"{self.duration_min:.1f} min (est. LLM cost ${float(stats.get('cost_usd') or 0):.2f})."
        )
        if self.case_results:
            cc = self.case_counts()
            bullets.append(
                f"Scripted cases: {cc['passed']}/{len(self.case_results)} passed, {cc['failed']} failed, {cc['blocked']} blocked."
            )
        if self.review_findings:
            bullets.append(f"{len(self.review_findings)} low-confidence finding(s) need human review.")
        return bullets[:5]

    def wcag_groups(self) -> list[tuple[str, str, list[Finding]]]:
        groups: dict[str, list[Finding]] = {}
        for f in self.findings:
            if f.category != "accessibility":
                continue
            for crit in f.wcag or ["unmapped"]:
                groups.setdefault(crit, []).append(f)

        def key(c: str) -> tuple[int, ...]:
            return tuple(int(x) for x in c.split(".")) if c[0].isdigit() else (99,)

        return [
            (c, WCAG_NAMES.get(c, "Other / best practice" if c == "unmapped" else ""), groups[c])
            for c in sorted(groups, key=key)
        ]

    def release_verdict(self) -> dict[str, Any]:
        blocking: list[Finding] = []
        risks: list[str] = []
        reasons: list[str] = []
        for f in self.main_findings:
            if f.severity == "critical" or (
                f.severity == "major" and f.category in ("crash", "functional", "security-hint")
            ):
                blocking.append(f)
        failed_cases = [c for c in self.case_results if c.get("status") in ("failed", "error")]
        blocked_cases = [c for c in self.case_results if c.get("status") == "blocked"]
        majors = [f for f in self.main_findings if f.severity == "major" and f not in blocking]
        minors = [f for f in self.main_findings if f.severity in ("minor", "trivial")]
        status = self.run.get("status")
        if blocking:
            reasons.append(
                f"{len(blocking)} blocking issue(s): critical or major functional/crash bugs are open."
            )
        if failed_cases:
            reasons.append(
                f"{len(failed_cases)} scripted test case(s) failed: "
                + ", ".join(c["case_id"] for c in failed_cases)
                + "."
            )
        if blocked_cases:
            risks.append(f"{len(blocked_cases)} test case(s) were blocked and not fully verified.")
        if majors:
            risks.append(f"{len(majors)} major non-blocking issue(s) (e.g. {majors[0].title}).")
        if len(minors) > 0:
            risks.append(f"{len(minors)} minor/trivial issue(s).")
        if self.review_findings:
            risks.append(f"{len(self.review_findings)} finding(s) still need human review.")
        if status not in ("completed",):
            risks.append(f"The run did not complete normally (status: {status}); coverage may be partial.")
        if reasons:
            verdict = "no-go"
        elif risks:
            verdict = "go-with-risks"
        else:
            verdict = "go"
            reasons.append("No blocking issues, all scripted cases passed and the run completed.")
        return {"verdict": verdict, "reasons": reasons, "risks": risks, "blocking": blocking}


def load_report_data(run_id: str) -> ReportData:
    with db_session() as s:
        run = s.get(Run, run_id)
        if run is None:
            raise ValueError(f"run {run_id} not found")
        app = s.get(App, run.app_id)
        rows = s.scalars(select(FindingRow).where(FindingRow.run_id == run_id)).all()
        findings = [repo.finding_model(r) for r in rows if r.status != "dismissed"]
        dismissed = sum(1 for r in rows if r.status == "dismissed")
        steps = [
            repo.step_dict(x)
            for x in s.scalars(select(Step).where(Step.run_id == run_id).order_by(Step.index))
        ]
        findings.sort(key=lambda f: (-SEVERITY_ORDER[f.severity], -f.confidence, f.created_at))
        return ReportData(
            run=repo.run_dict(run, app.name if app else None),
            app=repo.app_dict(app) if app else {},
            findings=findings,
            dismissed=dismissed,
            steps=steps,
            run_dir=Path(run.run_dir),
        )
