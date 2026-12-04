"""Exporter interface + the Markdown bug-report renderer used by every exporter."""

from __future__ import annotations

from typing import Any, Protocol

from pydantic import BaseModel

from qa_agent.reporting.findings import Finding


class ExportResult(BaseModel):
    ok: bool
    target: str
    url: str | None = None
    message: str = ""
    payload: dict[str, Any] | None = None


class ExportError(RuntimeError):
    pass


class Exporter(Protocol):
    name: str

    def configured(self) -> bool:
        """True when the required credentials/settings are present."""
        ...

    async def export(self, finding: Finding, context: dict[str, Any]) -> ExportResult: ...


def bug_report_markdown(f: Finding, context: dict[str, Any] | None = None) -> str:
    """'Copy as bug report' Markdown (also used as the GitHub/Jira/Linear issue body)."""
    ctx = context or {}
    env = f.environment or {}
    lines = [f"## {f.title}", ""]
    meta = [
        f"**Severity:** {f.severity}",
        f"**Category:** {f.category}",
        f"**Confidence:** {f.confidence:.0%} ({f.source})",
    ]
    if f.wcag:
        meta.append(f"**WCAG:** {', '.join(f.wcag)}")
    lines += [" · ".join(meta), ""]
    if f.description:
        lines += ["### Description", f.description, ""]
    if f.repro_steps:
        lines += ["### Steps to reproduce", *f.repro_steps, ""]
    if f.expected or f.actual:
        lines += ["### Expected", f.expected or "-", "", "### Actual", f.actual or "-", ""]
    ev = f.evidence
    evidence: list[str] = []
    if ev.request:
        evidence.append(f"- Request: `{ev.request}`")
    if ev.url:
        evidence.append(f"- Screen: {ev.url}")
    if ev.screenshot and ctx.get("screenshot_url"):
        evidence.append(f"- Screenshot: {ctx['screenshot_url']}")
    if evidence:
        lines += ["### Evidence", *evidence, ""]
    if ev.log_excerpt:
        lines += ["```", ev.log_excerpt[:3000], "```", ""]
    if env:
        lines += ["### Environment"]
        for k, v in env.items():
            if v:
                lines.append(f"- {k.replace('_', ' ').capitalize()}: {v}")
        lines.append("")
    if ctx.get("run_url"):
        lines.append(f"_Found by QA Agent — run {ctx['run_url']}_")
    else:
        lines.append("_Found by QA Agent_")
    return "\n".join(lines)


def get_exporter(name: str) -> Exporter:
    from qa_agent.reporting.exporters import github, jira, linear, slack

    registry: dict[str, Exporter] = {
        "github": github.GitHubExporter(),
        "jira": jira.JiraExporter(),
        "linear": linear.LinearExporter(),
        "slack": slack.SlackExporter(),
    }
    if name not in registry:
        raise ExportError(f"unknown exporter '{name}'")
    return registry[name]


def exporters_status() -> list[dict[str, Any]]:
    out = []
    for name in ("github", "jira", "linear", "slack"):
        e = get_exporter(name)
        out.append({"name": name, "configured": e.configured(), "stub": name != "github"})
    return out
