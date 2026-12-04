"""Slack exporter — interface + stub.

TODO(slack): implement.
- Env: QA_AGENT_SLACK_WEBHOOK_URL (incoming webhook).
- POST a message with blocks: header (severity + title), section (description), repro steps, link to the run.
Until then ``export()`` returns the payload it *would* send so the UI can show/copy it.
"""

from __future__ import annotations

import os
from typing import Any

from qa_agent.reporting.exporters.base import ExportResult
from qa_agent.reporting.findings import Finding


class SlackExporter:
    name = "slack"

    def configured(self) -> bool:
        return bool(os.environ.get("QA_AGENT_SLACK_WEBHOOK_URL"))

    async def export(self, finding: Finding, context: dict[str, Any]) -> ExportResult:
        steps = "\n".join(finding.repro_steps[:10]) or "-"
        payload = {
            "text": f"[{finding.severity.upper()}] {finding.title}",
            "blocks": [
                {
                    "type": "header",
                    "text": {"type": "plain_text", "text": f"[{finding.severity}] {finding.title}"[:150]},
                },
                {"type": "section", "text": {"type": "mrkdwn", "text": finding.description[:2000] or "-"}},
                {"type": "section", "text": {"type": "mrkdwn", "text": f"*Steps to reproduce*\n{steps}"}},
                {
                    "type": "context",
                    "elements": [{"type": "mrkdwn", "text": context.get("run_url", "QA Agent")}],
                },
            ],
        }
        return ExportResult(
            ok=False,
            target="slack",
            message="Slack export is not implemented yet (stub). The payload below is what would be sent.",
            payload=payload,
        )
