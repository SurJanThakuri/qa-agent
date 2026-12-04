"""Exporters: Markdown bug report + GitHub Issues (mocked HTTP) + stubs."""

from __future__ import annotations

import json

import httpx
import pytest

from qa_agent.reporting.exporters.base import ExportError, bug_report_markdown, exporters_status, get_exporter
from qa_agent.reporting.exporters.github import GitHubExporter
from qa_agent.reporting.findings import Evidence, Finding


def finding() -> Finding:
    return Finding(
        title="Coupon WELCOME returns 500",
        description="Applying WELCOME fails.",
        severity="major",
        category="network",
        expected="Coupon applied",
        actual="Something went wrong",
        repro_steps=["1. Open /cart.html", '2. Type "WELCOME" into the textbox "Coupon"', "3. Observe: 500"],
        evidence=Evidence(
            request="POST /api/coupon -> 500", log_excerpt="trace", screenshot="steps/0001.png"
        ),
        environment={"platform": "web", "browser": "chromium 140"},
    )


def test_markdown_bug_report() -> None:
    md = bug_report_markdown(finding(), {"run_url": "http://x/runs/1", "screenshot_url": "http://x/s.png"})
    assert md.startswith("## Coupon WELCOME returns 500")
    for part in (
        "**Severity:** major",
        "### Steps to reproduce",
        "1. Open /cart.html",
        "### Expected",
        "`POST /api/coupon -> 500`",
        "Screenshot: http://x/s.png",
        "- Browser: chromium 140",
        "run http://x/runs/1",
    ):
        assert part in md


async def test_github_export_with_mock_transport() -> None:
    seen: dict[str, object] = {}

    def handler(req: httpx.Request) -> httpx.Response:
        seen["url"] = str(req.url)
        seen["auth"] = req.headers["authorization"]
        seen["body"] = json.loads(req.content)
        return httpx.Response(201, json={"html_url": "https://github.com/o/r/issues/7", "number": 7})

    gh = GitHubExporter(token="t0k", repo="o/r", transport=httpx.MockTransport(handler))
    res = await gh.export(finding(), {})
    assert res.ok and res.url == "https://github.com/o/r/issues/7" and "#7" in res.message
    assert seen["url"] == "https://api.github.com/repos/o/r/issues" and seen["auth"] == "Bearer t0k"
    body = seen["body"]
    assert isinstance(body, dict) and body["title"].startswith("[QA]") and "severity: major" in body["labels"]

    def fail(req: httpx.Request) -> httpx.Response:
        return httpx.Response(404, json={"message": "Not Found"})

    with pytest.raises(ExportError, match="404"):
        await GitHubExporter(token="t", repo="o/r", transport=httpx.MockTransport(fail)).export(finding(), {})


async def test_unconfigured_and_stubs(monkeypatch: pytest.MonkeyPatch) -> None:
    for k in ("QA_AGENT_GITHUB_TOKEN", "GITHUB_TOKEN", "QA_AGENT_GITHUB_REPO"):
        monkeypatch.delenv(k, raising=False)
    with pytest.raises(ExportError, match="QA_AGENT_GITHUB_TOKEN"):
        await GitHubExporter().export(finding(), {})
    for name in ("jira", "linear", "slack"):
        res = await get_exporter(name).export(finding(), {})
        assert not res.ok and "stub" in res.message and res.payload
    status = {s["name"]: s for s in exporters_status()}
    assert status["github"]["stub"] is False and status["jira"]["stub"] is True
