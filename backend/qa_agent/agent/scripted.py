"""Scripted mode: plain-English YAML test cases executed by the agent, with an optional exploratory hand-off."""

from __future__ import annotations

import time
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal

import yaml
from pydantic import BaseModel, Field, ValidationError, field_validator

from qa_agent.agent.llm import ToolCall
from qa_agent.agent.prompts import load_prompt
from qa_agent.config import Platform

if TYPE_CHECKING:
    from qa_agent.agent.loop import AgentSession

ItemStatus = Literal["pending", "passed", "failed", "blocked", "error"]
CaseStatus = Literal["passed", "failed", "blocked", "error"]
MAX_ACTIONS_PER_ITEM = 10


class TestCaseError(ValueError):
    __test__ = False

    def __init__(self, message: str, line: int | None = None) -> None:
        super().__init__(message if line is None else f"line {line}: {message}")
        self.line = line


class TestCase(BaseModel):
    __test__ = False
    model_config = {"extra": "forbid"}

    id: str
    title: str
    platforms: list[Platform] = Field(default_factory=lambda: list[Platform](["web", "android"]))
    tags: list[str] = Field(default_factory=list)
    preconditions: str = ""
    steps: list[str] = Field(min_length=1)
    expect: list[str] = Field(default_factory=list)
    explore_after: int = Field(0, ge=0, le=500)

    @field_validator("id", "title")
    @classmethod
    def _nonempty(cls, v: str) -> str:
        if not str(v).strip():
            raise ValueError("must not be empty")
        return str(v).strip()

    @field_validator("steps", "expect")
    @classmethod
    def _strings(cls, v: list[Any]) -> list[str]:
        out = []
        for i, s in enumerate(v, 1):
            if not isinstance(s, str) or not s.strip():
                raise ValueError(f"item {i} must be a non-empty string")
            out.append(s.strip())
        return out

    @field_validator("tags")
    @classmethod
    def _tags(cls, v: list[Any]) -> list[str]:
        return [str(t).strip().lower() for t in v if str(t).strip()]

    def checklist(self) -> list[dict[str, Any]]:
        items = [{"index": i, "kind": "step", "text": s} for i, s in enumerate(self.steps, 1)]
        n = len(items)
        items += [{"index": n + j, "kind": "expect", "text": e} for j, e in enumerate(self.expect, 1)]
        return items


def parse_test_case(text: str) -> TestCase:
    """Parse + validate YAML. Raises ``TestCaseError`` with a readable message (and line when known)."""
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as e:
        mark = getattr(e, "problem_mark", None)
        raise TestCaseError(
            f"invalid YAML: {getattr(e, 'problem', e)}", mark.line + 1 if mark else None
        ) from e
    if not isinstance(data, dict):
        raise TestCaseError("a test case must be a YAML mapping with id, title and steps")
    try:
        return TestCase.model_validate(data)
    except ValidationError as e:
        msgs = []
        for err in e.errors():
            loc = ".".join(str(p) for p in err["loc"])
            msgs.append(f"{loc}: {err['msg']}")
        raise TestCaseError("; ".join(msgs)) from e


def dump_test_case(tc: TestCase) -> str:
    data = tc.model_dump()
    if not data["explore_after"]:
        data.pop("explore_after")
    return yaml.safe_dump(data, sort_keys=False, allow_unicode=True)


def load_test_cases(directory: Path) -> list[tuple[Path, TestCase]]:
    out: list[tuple[Path, TestCase]] = []
    if not directory.exists():
        return out
    for p in sorted(directory.rglob("*.y*ml")):
        if p.name.startswith("_") or p.name in ("suites.yaml", "suites.yml"):
            continue
        out.append((p, parse_test_case(p.read_text(encoding="utf-8"))))
    return out


class Suite(BaseModel):
    name: str
    description: str = ""
    case_ids: list[str] = Field(default_factory=list)
    tags: list[str] = Field(default_factory=list)
    platform: Platform | None = None


def load_suites(directory: Path) -> list[Suite]:
    out: list[Suite] = []
    for p in sorted(directory.rglob("suites.y*ml")):
        data = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
        out += [Suite.model_validate(s) for s in data.get("suites", [])]
    return out


def select_cases(
    cases: list[TestCase],
    tags: list[str] | None = None,
    platform: str | None = None,
    ids: list[str] | None = None,
) -> list[TestCase]:
    tagset = {t.lower() for t in tags or []}
    out = []
    for c in cases:
        if ids and c.id not in ids:
            continue
        if tagset and not tagset & set(c.tags):
            continue
        if platform and platform not in c.platforms:
            continue
        out.append(c)
    return out


def suite_cases(suite: Suite, cases: list[TestCase]) -> list[TestCase]:
    return select_cases(cases, tags=suite.tags or None, platform=suite.platform, ids=suite.case_ids or None)


# ------------------------------------------------------------------ results


class ItemResult(BaseModel):
    index: int
    kind: Literal["step", "expect"]
    text: str
    status: ItemStatus = "pending"
    evidence: str = ""
    screenshot: str | None = None
    agent_steps: list[int] = Field(default_factory=list)


class CaseResult(BaseModel):
    case_id: str
    title: str
    status: CaseStatus = "error"
    items: list[ItemResult] = Field(default_factory=list)
    started_at: float = Field(default_factory=time.time)
    duration_s: float = 0
    error: str | None = None
    explore_steps: int = 0

    def compute_status(self) -> CaseStatus:
        st = [i.status for i in self.items]
        if "error" in st or "pending" in st:
            return "error"
        if "failed" in st:
            return "failed"
        if "blocked" in st:
            return "blocked"
        return "passed"


class ScriptedController:
    mode = "scripted"

    def __init__(self, tc: TestCase) -> None:
        self.tc = tc
        self.items = [ItemResult(index=i["index"], kind=i["kind"], text=i["text"]) for i in tc.checklist()]
        self.current: int | None = 1 if self.items else None
        self.actions_on_current = 0

    def system_prompt(self) -> str:
        return load_prompt("mode_scripted")

    def goal_text(self) -> str:
        lines = [f"Test case {self.tc.id}: {self.tc.title}"]
        if self.tc.preconditions:
            lines.append(f"Preconditions: {self.tc.preconditions}")
        lines.append("Checklist:")
        for it in self.items:
            mark = "  <== CURRENT" if it.index == self.current else ""
            kind = "Step" if it.kind == "step" else "Expect"
            lines.append(f"{it.index}. [{it.status}] {kind}: {it.text}{mark}")
        return "\n".join(lines)

    def context(self) -> dict[str, Any]:
        return {
            "checklist": [i.model_dump() for i in self.items],
            "current_item": self.current,
            "test_case": self.tc.id,
            "preconditions": self.tc.preconditions,
        }

    def _advance(self) -> None:
        self.actions_on_current = 0
        nxt = next((i.index for i in self.items if i.status == "pending"), None)
        self.current = nxt

    def _record(self, it: ItemResult, status: ItemStatus, evidence: str, session: AgentSession) -> None:
        it.status = status
        it.evidence = session.redact(evidence)[:1000]
        it.screenshot = session.current_shot
        if status in ("failed", "blocked", "error") and it.kind == "step":
            # later steps cannot run meaningfully; expectations depend on the steps
            for other in self.items:
                if other.index > it.index and other.status == "pending":
                    other.status = "blocked"
                    other.evidence = f"Blocked by step {it.index} ({status})."

    def on_tool(self, call: ToolCall, session: AgentSession) -> str | None:
        if call.name != "mark_step_result":
            return f"Tool '{call.name}' is not available here."
        try:
            idx = int(call.input.get("step_index", 0))
        except (TypeError, ValueError):
            return "mark_step_result needs an integer step_index."
        status = call.input.get("status")
        if status not in ("passed", "failed", "blocked", "error"):
            return f"Invalid status {status!r}."
        it = next((i for i in self.items if i.index == idx), None)
        if it is None:
            return f"There is no checklist item {idx}."
        if it.status != "pending":
            return f"Item {idx} is already marked {it.status}."
        if self.current is not None and idx != self.current:
            return f"Work on item {self.current} first (you marked {idx})."
        self._record(it, status, str(call.input.get("evidence", "")), session)
        self._advance()
        session.current_item = self.current
        return None

    def on_step(self, session: AgentSession) -> None:
        if self.current is None:
            return
        last = session.steps[-1] if session.steps else None
        if last is not None and last.action is not None:
            it = next(i for i in self.items if i.index == self.current)
            it.agent_steps.append(last.index)
            self.actions_on_current += 1
            if self.actions_on_current >= MAX_ACTIONS_PER_ITEM:
                self._record(
                    it,
                    "error",
                    f"The agent could not complete this item within {MAX_ACTIONS_PER_ITEM} actions.",
                    session,
                )
                self._advance()
        session.current_item = self.current

    def done(self) -> bool:
        return self.current is None

    def finalize(self, reason: str) -> None:
        for it in self.items:
            if it.status == "pending":
                it.status = "blocked" if reason == "cancelled" else "error"
                it.evidence = it.evidence or f"Not executed: {reason}."


async def run_test_case(session: AgentSession, tc: TestCase, reset: bool = True) -> CaseResult:
    """Execute one test case (then ``explore_after`` exploration steps from its end state)."""
    from qa_agent.agent.explorer import run_exploration

    result = CaseResult(case_id=tc.id, title=tc.title)
    t0 = time.monotonic()
    session.phase = "scripted"
    session.current_test_case = tc.id
    controller = ScriptedController(tc)
    session.current_item = controller.current
    await session.emit(
        {
            "type": "case_started",
            "case_id": tc.id,
            "title": tc.title,
            "items": [i.model_dump() for i in controller.items],
        }
    )
    try:
        if reset:
            await session.reset_app(f"start of test case {tc.id}")
        reason = await session.run_phase(controller)
        if not controller.done():
            controller.finalize(reason)
            if reason not in ("cancelled",):
                result.error = reason
    except Exception as e:
        controller.finalize(f"error: {e}")
        result.error = f"{type(e).__name__}: {e}"
    result.items = controller.items
    result.status = result.compute_status()
    if result.error and result.status == "passed":
        result.status = "error"
    await session.final_check()
    if tc.explore_after and not session.control.cancelled and not session.budget_exhausted():
        before = session.action_steps
        note = (
            f"Hybrid hand-off: the scripted test case '{tc.id}: {tc.title}' just finished with status "
            f"{result.status}. Explore from this end state for about {tc.explore_after} steps, focusing on "
            "related functionality and edge cases."
        )
        await session.emit(
            {
                "type": "log",
                "level": "info",
                "message": f"{tc.id}: exploring {tc.explore_after} steps from end state",
            }
        )
        await run_exploration(
            session, f"Explore around: {tc.title}", max_steps=tc.explore_after, handoff_note=note
        )
        await session.final_check()
        result.explore_steps = session.action_steps - before
    result.duration_s = time.monotonic() - t0
    session.current_test_case = None
    session.current_item = None
    await session.emit({"type": "case_result", "result": result.model_dump()})
    return result
