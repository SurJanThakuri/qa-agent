"""Exploratory mode: charter-driven, coverage-guided exploration."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from qa_agent.agent.llm import ToolCall
from qa_agent.agent.prompts import load_prompt

if TYPE_CHECKING:
    from qa_agent.agent.loop import AgentSession

DEFAULT_CHARTER = (
    "Explore the whole app as a new user. Visit every screen, try every control, and try to break forms and "
    "flows (invalid input, edge cases, interruptions). Report every bug you find with evidence."
)


class ExploreController:
    mode = "explore"

    def __init__(self, charter: str | None = None, handoff_note: str | None = None) -> None:
        self.charter = (charter or "").strip() or DEFAULT_CHARTER
        self.handoff_note = handoff_note

    def system_prompt(self) -> str:
        return load_prompt("mode_explore")

    def goal_text(self) -> str:
        text = f"Charter: {self.charter}"
        if self.handoff_note:
            text += f"\n{self.handoff_note}"
        return text

    def context(self) -> dict[str, Any]:
        return {"charter": self.charter}

    def on_tool(self, call: ToolCall, session: AgentSession) -> str | None:
        return f"Tool '{call.name}' is not available in exploratory mode."

    def done(self) -> bool:
        return False

    def on_step(self, session: AgentSession) -> None:
        return None


async def run_exploration(
    session: AgentSession, charter: str | None, max_steps: int | None = None, handoff_note: str | None = None
) -> str:
    session.phase = "explore" if handoff_note is None else "hybrid"
    session.current_test_case = None
    session.current_item = None
    controller = ExploreController(charter, handoff_note)
    return await session.run_phase(controller, max_steps=max_steps)
