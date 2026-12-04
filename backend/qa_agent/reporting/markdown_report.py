"""Markdown reports. Screenshots are linked relative to the report file (runs/<id>/reports/ → ../steps/...)."""

from __future__ import annotations

import time

from qa_agent.reporting.analysis import REPORT_TITLES, SEVERITIES, ReportData
from qa_agent.reporting.findings import Finding


def _t(ts: float | None) -> str:
    return time.strftime("%Y-%m-%d %H:%M", time.localtime(ts)) if ts else "-"


def _cell(s: str) -> str:
    return (s or "").replace("|", "\\|").replace("\n", " ")


def _finding(f: Finding, full: bool = True) -> list[str]:
    meta = [f"**{f.severity.upper()}**", f.category, f.source, f"confidence {f.confidence:.0%}"]
    if f.wcag:
        meta.append("WCAG " + ", ".join(f.wcag))
    if f.screen_name:
        meta.append(f"screen: {f.screen_name}")
    out = [f"### {f.title}", "", " · ".join(meta), ""]
    if f.description:
        out += [f.description, ""]
    if f.expected or f.actual:
        out += [f"- **Expected:** {f.expected or '-'}", f"- **Actual:** {f.actual or '-'}", ""]
    if full and f.repro_steps:
        out += ["**Steps to reproduce**", "", *f.repro_steps, ""]
    if f.evidence.request:
        out += [f"Request: `{f.evidence.request}`", ""]
    if f.evidence.log_excerpt:
        out += ["```", f.evidence.log_excerpt[:1500], "```", ""]
    if f.evidence.screenshot:
        out += [f"![screenshot](../{f.evidence.screenshot})", ""]
    return out


def render_markdown(d: ReportData, rtype: str) -> str:
    r = d.run
    stats = r.get("stats") or {}
    L: list[str] = [
        f"# {REPORT_TITLES[rtype]} — {r.get('app_name')}",
        "",
        f"Run `{r['id']}` · {r['platform']} · {r['mode']} · status **{r['status']}** · {_t(r.get('created_at'))} · generated {_t(d.generated_at)}",
        "",
        "> Use against staging/test environments with test accounts only.",
        "",
    ]
    if rtype == "release":
        v = d.release_verdict()
        L += [f"## Recommendation: **{v['verdict'].upper()}**", ""]
        L += ["### Reasoning", "", *[f"- {x}" for x in v["reasons"]], ""]
        if v["risks"]:
            L += ["### Risks", "", *[f"- {x}" for x in v["risks"]], ""]
        L += [f"### Blocking issues ({len(v['blocking'])})", ""]
        if not v["blocking"]:
            L += ["None.", ""]
        for f in v["blocking"]:
            L += _finding(f, full=False)
    L += ["## Executive summary", "", *[f"- {b}" for b in d.executive_summary()], ""]
    c = d.counts()
    L += [
        "| Critical | Major | Minor | Trivial | Screens | Steps | Duration |",
        "|---|---|---|---|---|---|---|",
        f"| {c['critical']} | {c['major']} | {c['minor']} | {c['trivial']} | {len(d.screens)} | {stats.get('steps', len(d.steps))} | {d.duration_min:.1f} min |",
        "",
        "## Scope & environment",
        "",
        f"- **Charter:** {r.get('charter') or ('Test cases: ' + ', '.join(r.get('test_case_ids') or [])) or 'default'}",
    ]
    if r.get("persona"):
        L.append(f"- **Persona:** {r['persona']}")
    for k, v in (r.get("environment") or {}).items():
        if v:
            L.append(f"- **{k.replace('_', ' ').capitalize()}:** {v}")
    L += [
        f"- **Model:** {r.get('model') or r.get('llm')}",
        f"- **Budget used:** {stats.get('steps', 0)}/{stats.get('max_steps', '?')} steps, ${float(stats.get('cost_usd') or 0):.2f} of ${stats.get('max_cost_usd', '?')}, stop: {r.get('stop_reason') or '-'}",
        f"- **Screens visited:** {', '.join(d.screens) or '-'}",
    ]
    if d.dismissed:
        L.append(f"- {d.dismissed} dismissed finding(s) excluded.")
    L.append("")
    if rtype in ("execution", "release") or (rtype == "bug" and d.case_results):
        cc = d.case_counts()
        L += [
            "## Test execution",
            "",
            f"Passed **{cc['passed']}** · Failed **{cc['failed']}** · Blocked **{cc['blocked']}** · Error **{cc['error']}**",
            "",
        ]
        if d.case_results:
            L += ["| Case | Title | Status | Items passed |", "|---|---|---|---|"]
            for cr in d.case_results:
                items = cr.get("items", [])
                L.append(
                    f"| {cr['case_id']} | {_cell(cr['title'])} | **{cr['status']}** | {sum(1 for i in items if i['status'] == 'passed')}/{len(items)} |"
                )
            L.append("")
        else:
            L += ["_No scripted test cases in this run._", ""]
        if rtype == "execution":
            for cr in d.case_results:
                L += [
                    f"### {cr['case_id']} · {cr['title']} — {cr['status']}",
                    "",
                    "| # | Item | Result | Evidence |",
                    "|---|---|---|---|",
                ]
                for it in cr.get("items", []):
                    kind = "Expect: " if it["kind"] == "expect" else ""
                    L.append(
                        f"| {it['index']} | {_cell(kind + it['text'])} | **{it['status']}** | {_cell(it.get('evidence', ''))} |"
                    )
                L.append("")
                for it in cr.get("items", []):
                    if it["status"] in ("failed", "error") and it.get("screenshot"):
                        L += [
                            f"Item {it['index']} ({it['status']}):",
                            "",
                            f"![item {it['index']}](../{it['screenshot']})",
                            "",
                        ]
    if rtype == "bug":
        groups = d.by_severity()
        for s in SEVERITIES:
            if groups[s]:
                L += [f"## {s.capitalize()} ({len(groups[s])})", ""]
                for f in groups[s]:
                    L += _finding(f)
        if not d.findings:
            L += ["## Findings", "", "No findings.", ""]
        if d.review_findings:
            L += [
                f"## Needs human review ({len(d.review_findings)})",
                "",
                "_Low-confidence model judgments._",
                "",
            ]
            for f in d.review_findings:
                L += _finding(f)
    if rtype == "a11y":
        groups_w = d.wcag_groups()
        L += ["## Accessibility findings by WCAG criterion", ""]
        if not groups_w:
            L += ["No accessibility violations detected on the visited screens.", ""]
        else:
            L += ["| Criterion | Name | Issues |", "|---|---|---|"]
            for crit, name, fs in groups_w:
                L.append(f"| {crit if crit != 'unmapped' else '—'} | {name} | {len(fs)} |")
            L.append("")
            for crit, name, fs in groups_w:
                L += [f"## {'WCAG ' + crit if crit != 'unmapped' else 'Best practice'} {name}", ""]
                for f in fs:
                    L += _finding(f, full=False)
    L += ["---", f"_Generated by QA Agent · {len(d.findings)} findings_", ""]
    return "\n".join(L)
