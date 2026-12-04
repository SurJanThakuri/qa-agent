"""Jira exporter — interface + stub.

TODO(jira): implement.
- Env: QA_AGENT_JIRA_URL, QA_AGENT_JIRA_EMAIL, QA_AGENT_JIRA_TOKEN, QA_AGENT_JIRA_PROJECT.
- POST {url}/rest/api/3/issue with fields {project: {key}, summary, description (Atlassian Document Format,
  converted from the Markdown bug report), issuetype: {name: "Bug"}, priority mapped from severity, labels}.
- Upload the evidence screenshot via /rest/api/3/issue/{key}/attachments.
Until then ``export()`` returns the payload it *would* send so the UI can show/copy it.
"""

from __future__ import annotations

import os
from typing import Any

from qa_agent.reporting.exporters.base import ExportResult, bug_report_markdown
from qa_agent.reporting.findings import Finding

PRIORITY = {"critical": "Highest", "major": "High", "minor": "Medium", "trivial": "Low"}


class JiraExporter:
    name = "jira"

    def configured(self) -> bool:
        return all(
            os.environ.get(k) for k in ("QA_AGENT_JIRA_URL", "QA_AGENT_JIRA_TOKEN", "QA_AGENT_JIRA_PROJECT")
        )

    async def export(self, finding: Finding, context: dict[str, Any]) -> ExportResult:
        payload = {
            "fields": {
                "project": {"key": os.environ.get("QA_AGENT_JIRA_PROJECT", "QA")},
                "summary": f"[QA] {finding.title}",
                "issuetype": {"name": "Bug"},
                "priority": {"name": PRIORITY[finding.severity]},
                "labels": ["qa-agent", finding.category],
                "description": bug_report_markdown(finding, context),
            }
        }
        return ExportResult(
            ok=False,
            target="jira",
            message="Jira export is not implemented yet (stub). The payload below is what would be sent.",
            payload=payload,
        )
