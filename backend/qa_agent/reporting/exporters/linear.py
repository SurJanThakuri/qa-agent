"""Linear exporter — interface + stub.

TODO(linear): implement.
- Env: QA_AGENT_LINEAR_API_KEY, QA_AGENT_LINEAR_TEAM_ID.
- GraphQL ``issueCreate(input: {teamId, title, description, priority, labelIds})`` at https://api.linear.app/graphql
  (description is Markdown; priority 1=urgent … 4=low mapped from severity).
Until then ``export()`` returns the payload it *would* send so the UI can show/copy it.
"""

from __future__ import annotations

import os
from typing import Any

from qa_agent.reporting.exporters.base import ExportResult, bug_report_markdown
from qa_agent.reporting.findings import Finding

PRIORITY = {"critical": 1, "major": 2, "minor": 3, "trivial": 4}


class LinearExporter:
    name = "linear"

    def configured(self) -> bool:
        return bool(os.environ.get("QA_AGENT_LINEAR_API_KEY") and os.environ.get("QA_AGENT_LINEAR_TEAM_ID"))

    async def export(self, finding: Finding, context: dict[str, Any]) -> ExportResult:
        payload = {
            "query": "mutation($input: IssueCreateInput!) { issueCreate(input: $input) { issue { url } } }",
            "variables": {
                "input": {
                    "teamId": os.environ.get("QA_AGENT_LINEAR_TEAM_ID", "<team-id>"),
                    "title": f"[QA] {finding.title}",
                    "description": bug_report_markdown(finding, context),
                    "priority": PRIORITY[finding.severity],
                }
            },
        }
        return ExportResult(
            ok=False,
            target="linear",
            message="Linear export is not implemented yet (stub). The payload below is what would be sent.",
            payload=payload,
        )
