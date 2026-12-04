"""GitHub Issues exporter (working). Needs QA_AGENT_GITHUB_TOKEN (or GITHUB_TOKEN) and QA_AGENT_GITHUB_REPO=owner/repo."""

from __future__ import annotations

import os
from typing import Any

import httpx

from qa_agent.reporting.exporters.base import ExportError, ExportResult, bug_report_markdown
from qa_agent.reporting.findings import Finding

SEVERITY_LABEL = {
    "critical": "severity: critical",
    "major": "severity: major",
    "minor": "severity: minor",
    "trivial": "severity: trivial",
}


class GitHubExporter:
    name = "github"

    def __init__(
        self,
        token: str | None = None,
        repo: str | None = None,
        api_url: str = "https://api.github.com",
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._token = token
        self._repo = repo
        self.api_url = api_url
        self.transport = transport

    @property
    def token(self) -> str | None:
        return self._token or os.environ.get("QA_AGENT_GITHUB_TOKEN") or os.environ.get("GITHUB_TOKEN")

    @property
    def repo(self) -> str | None:
        return self._repo or os.environ.get("QA_AGENT_GITHUB_REPO")

    def configured(self) -> bool:
        return bool(self.token and self.repo)

    def payload(self, f: Finding, context: dict[str, Any]) -> dict[str, Any]:
        return {
            "title": f"[QA] {f.title}"[:250],
            "body": bug_report_markdown(f, context),
            "labels": ["qa-agent", "bug", SEVERITY_LABEL[f.severity], f.category],
        }

    async def export(self, finding: Finding, context: dict[str, Any]) -> ExportResult:
        if not self.configured():
            raise ExportError(
                "GitHub export needs QA_AGENT_GITHUB_TOKEN (or GITHUB_TOKEN) and QA_AGENT_GITHUB_REPO=owner/repo"
            )
        payload = self.payload(finding, context)
        headers = {
            "Authorization": f"Bearer {self.token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "qa-agent",
        }
        async with httpx.AsyncClient(base_url=self.api_url, timeout=20, transport=self.transport) as c:
            r = await c.post(f"/repos/{self.repo}/issues", json=payload, headers=headers)
        if r.status_code >= 300:
            raise ExportError(f"GitHub API returned {r.status_code}: {r.text[:300]}")
        data = r.json()
        return ExportResult(
            ok=True, target="github", url=data.get("html_url"), message=f"Created issue #{data.get('number')}"
        )
