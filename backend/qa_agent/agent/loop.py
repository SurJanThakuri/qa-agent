"""The agent loop shared by exploratory and scripted modes.

observe → oracles → LLM decides (tool call) → guard/validate → act → persist step → repeat
until a budget runs out, the controller is done, ``finish`` is called, or the user cancels.
"""

from __future__ import annotations

import asyncio
import base64
import json
import logging
import time
import uuid
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

from pydantic import BaseModel, Field, ValidationError

from qa_agent.agent.app_map import AppMap
from qa_agent.agent.attacks import suggest_attacks
from qa_agent.agent.llm import LLMClient, LLMError, LLMRequest, LLMResponse, ToolCall, Usage
from qa_agent.agent.prompts import load_prompt
from qa_agent.config import AppConfig, Budgets, Settings, get_settings
from qa_agent.drivers.base import (
    ACTION_TYPES,
    ActionAdapter,
    ActionResult,
    Driver,
    DriverUnavailableError,
    Observation,
    describe_action,
    missing_capability,
)
from qa_agent.drivers.ui_tree import UIElement, find_element, render_compact, screen_name
from qa_agent.oracles.base import Oracle, OracleContext, default_oracles, run_oracles
from qa_agent.reporting.findings import Evidence, Finding, FindingStore, StepLike, build_repro_steps
from qa_agent.safety import Redactor, destructive_match, host_allowed

log = logging.getLogger(__name__)

EventSink = Callable[[dict[str, Any]], Awaitable[None]]
RECENT_STEPS = 8
MAX_IDLE = 3
MAX_LLM_FAILURES = 3


class RunAborted(RuntimeError):
    pass


# ------------------------------------------------------------------ control


class RunControl:
    """Pause / resume / cancel and destructive-action approvals. Driven by the API or CLI."""

    def __init__(self) -> None:
        self._running = asyncio.Event()
        self._running.set()
        self.cancelled = False
        self._approvals: dict[str, asyncio.Future[bool]] = {}
        self.pending: dict[str, dict[str, Any]] = {}

    @property
    def paused(self) -> bool:
        return not self._running.is_set()

    def pause(self) -> None:
        self._running.clear()

    def resume(self) -> None:
        self._running.set()

    def cancel(self) -> None:
        self.cancelled = True
        self._running.set()
        for fut in self._approvals.values():
            if not fut.done():
                fut.set_result(False)

    async def checkpoint(self) -> None:
        await self._running.wait()

    async def request_approval(self, request_id: str, payload: dict[str, Any], timeout: float) -> bool:
        fut: asyncio.Future[bool] = asyncio.get_running_loop().create_future()
        self._approvals[request_id] = fut
        self.pending[request_id] = payload
        try:
            return await asyncio.wait_for(fut, timeout)
        except TimeoutError:
            return False
        finally:
            self._approvals.pop(request_id, None)
            self.pending.pop(request_id, None)

    def resolve_approval(self, request_id: str, approved: bool) -> bool:
        fut = self._approvals.get(request_id)
        if fut is None or fut.done():
            return False
        fut.set_result(approved)
        return True


# ------------------------------------------------------------------ records


class StepRecord(BaseModel):
    index: int
    phase: str = "explore"
    action: dict[str, Any] | None = None
    description: str = ""
    reasoning: str = ""
    ok: bool = True
    error: str | None = None
    screenshot: str | None = None
    tree_path: str | None = None
    tree_hash: str = ""
    fingerprint: str = ""
    screen_name: str = ""
    url: str | None = None
    element: dict[str, Any] | None = None  # targeted element: id, label, bounds (for highlighting)
    finding_ids: list[str] = Field(default_factory=list)
    oracle_hits: list[str] = Field(default_factory=list)
    duration_ms: float = 0
    tokens_in: int = 0
    tokens_out: int = 0
    cost_usd: float = 0
    is_reset: bool = False
    test_case_id: str | None = None
    checklist_item: int | None = None
    started_at: float = Field(default_factory=time.time)
    image_sent: bool = False


class RunOutcome(BaseModel):
    status: str  # completed | cancelled | error | budget_exhausted
    reason: str = ""
    summary: str = ""


class Controller(Protocol):
    mode: str

    def system_prompt(self) -> str: ...
    def goal_text(self) -> str: ...
    def context(self) -> dict[str, Any]: ...
    def on_tool(self, call: ToolCall, session: AgentSession) -> str | None: ...
    def done(self) -> bool: ...
    def on_step(self, session: AgentSession) -> None: ...


@dataclass
class SessionConfig:
    budgets: Budgets
    run_dir: Path
    headless_ci: bool = False
    persona: str | None = None
    known_issues: list[dict[str, Any]] = field(default_factory=list)
    visual_checks: bool = False
    recent_steps: int = RECENT_STEPS


def persona_text(name: str | None) -> str:
    if not name:
        return ""
    for line in load_prompt("personas").splitlines():
        key, _, text = line.partition(":")
        if key.strip() == name:
            return f"\n## Persona\n{text.strip()}\n"
    return ""


class AgentSession:
    """One run: a driver + LLM + app map + findings, shared by every phase (scripted cases, exploration)."""

    def __init__(
        self,
        driver: Driver,
        llm: LLMClient,
        app: AppConfig,
        cfg: SessionConfig,
        sink: EventSink | None = None,
        control: RunControl | None = None,
        app_map: AppMap | None = None,
        oracles: list[Oracle] | None = None,
        settings: Settings | None = None,
        secret_values: Mapping[str, str | Callable[[], str]] | None = None,
    ) -> None:
        self.driver = driver
        self.llm = llm
        self.app = app
        self.cfg = cfg
        self.sink = sink
        self.control = control or RunControl()
        self.settings = settings or get_settings()
        self.app_map = app_map or AppMap()
        self.app_map.reset_run_counters()
        self.oracles = oracles if oracles is not None else default_oracles(driver.platform, cfg.visual_checks)
        self.findings = FindingStore(cfg.known_issues)
        self.redact = Redactor(
            app.secret_env_names(),
            extra_values=[v for v in (secret_values or {}).values() if isinstance(v, str)],
        )
        self.steps: list[StepRecord] = []
        self.usage = Usage()
        self.started = time.monotonic()
        self.prev_obs: Observation | None = None
        self.last_action: Any = None
        self.last_element: UIElement | None = None
        self.last_result: ActionResult | None = None
        self.feedback: list[str] = []
        self.oracle_state: dict[str, Any] = {}
        self.finish_summary = ""
        self.finished = False
        self.idle = 0
        self.llm_failures = 0
        self._last_image_hash = ""
        self._last_image_step = -10
        self.environment: dict[str, Any] = {}
        self.start_url: str | None = None
        self.phase = "explore"
        self.current_test_case: str | None = None
        self.current_item: int | None = None
        self._pending_reset = False
        self.current_shot: str | None = None
        (cfg.run_dir / "steps").mkdir(parents=True, exist_ok=True)

    # ---------------------------------------------------------------- events

    async def emit(self, event: dict[str, Any]) -> None:
        if self.sink is None:
            return
        try:
            await self.sink(self.redact(event))
        except Exception as e:  # sinks must not kill the run
            log.warning("event sink failed: %s", e)

    async def status(self, status: str, **extra: Any) -> None:
        await self.emit({"type": "status", "status": status, **extra})

    # ---------------------------------------------------------------- lifecycle

    async def start(self) -> None:
        await self.status("starting")
        await self.driver.start(self.app)
        try:
            self.environment = self.driver.environment()
        except Exception:
            self.environment = {"platform": self.driver.platform}
        if self.app.web and self.driver.platform == "web":
            self.start_url = self.app.web.base_url + self.app.web.start_path
        if self.app.test_accounts:
            # which logins this run could use (names only; values never leave the driver)
            self.environment["accounts"] = [
                {"name": a.name, "mode": a.mode, "kind": a.identifier_kind} for a in self.app.test_accounts
            ]
        await self.status("running")

    async def stop(self) -> None:
        try:
            await self.driver.stop()
        except Exception as e:
            log.warning("driver stop failed: %s", e)
        try:
            art = await self.driver.collect_artifacts(self.cfg.run_dir)
            await self.emit(
                {
                    "type": "artifacts",
                    "video": _rel(art.video, self.cfg.run_dir),
                    "har": _rel(art.har, self.cfg.run_dir),
                    "logcat": _rel(art.logcat, self.cfg.run_dir),
                }
            )
        except Exception as e:
            log.warning("collect artifacts failed: %s", e)

    async def reset_app(self, reason: str = "") -> None:
        await self.driver.reset()
        self.prev_obs = None
        self.last_action = None
        self.last_element = None
        rec = StepRecord(
            index=len(self.steps) + 1,
            phase=self.phase,
            description=f"Reset app state{(': ' + reason) if reason else ''}",
            is_reset=True,
            test_case_id=self.current_test_case,
        )
        self.steps.append(rec)
        await self.emit({"type": "step", "step": rec.model_dump()})

    # ---------------------------------------------------------------- budgets

    @property
    def elapsed_min(self) -> float:
        return (time.monotonic() - self.started) / 60

    @property
    def action_steps(self) -> int:
        return sum(1 for s in self.steps if not s.is_reset)

    def budget_exhausted(self) -> str | None:
        b = self.cfg.budgets
        if self.action_steps >= b.max_steps:
            return f"step budget reached ({b.max_steps})"
        if self.elapsed_min >= b.max_minutes:
            return f"time budget reached ({b.max_minutes} min)"
        if self.usage.cost_usd >= b.max_cost_usd:
            return f"cost budget reached (${b.max_cost_usd:.2f})"
        return None

    def budget_snapshot(self) -> dict[str, Any]:
        b = self.cfg.budgets
        return {
            "steps": self.action_steps,
            "max_steps": b.max_steps,
            "minutes": round(self.elapsed_min, 2),
            "max_minutes": b.max_minutes,
            "cost_usd": round(self.usage.cost_usd, 4),
            "max_cost_usd": b.max_cost_usd,
            "tokens_in": self.usage.input_tokens
            + self.usage.cache_read_tokens
            + self.usage.cache_write_tokens,
            "tokens_out": self.usage.output_tokens,
            "screens": len([s for s in self.app_map.screens.values() if s.run_visits]),
            "screens_total": len(self.app_map.screens),
        }

    # ---------------------------------------------------------------- observe + recovery

    async def _observe(self) -> Observation:
        try:
            return await self.driver.observe()
        except DriverUnavailableError:
            raise
        except Exception as e:
            return await self._recover(e)

    async def _recover(self, err: Exception) -> Observation:
        """The app or driver crashed: record a finding and try reset, then a full restart."""
        f = Finding(
            title=f"App/driver crashed: {str(err).splitlines()[0][:120]}",
            description=f"The {self.driver.platform} session failed while testing: {err}",
            severity="critical",
            category="crash",
            confidence=0.7,
            oracle="driver",
            step_index=len(self.steps),
            evidence=Evidence(log_excerpt=str(err)[:2000]),
            dedupe_key=f"driver-crash|{type(err).__name__}",
        )
        await self._add_finding(f)
        await self.emit(
            {"type": "log", "level": "warning", "message": f"Recovering from driver error: {err}"}
        )
        try:
            await self.reset_app("recovery after crash")
            return await self.driver.observe()
        except Exception:
            pass
        try:
            await self.driver.stop()
        except Exception:
            pass
        try:
            await self.driver.start(self.app)
            return await self.driver.observe()
        except Exception as e2:
            raise RunAborted(f"Could not recover the app after a crash: {e2}") from e2

    # ---------------------------------------------------------------- findings

    async def _add_finding(self, f: Finding) -> tuple[Finding, bool]:
        if not f.environment:
            f.environment = dict(self.environment)
            f.environment["timestamp"] = time.strftime("%Y-%m-%d %H:%M:%S")
        if not f.repro_steps:
            step_idx = f.step_index if f.step_index is not None else len(self.steps)
            f.repro_steps = build_repro_steps(
                [
                    StepLike(
                        index=s.index,
                        description=s.description,
                        action_type=(s.action or {}).get("type", "reset" if s.is_reset else "none"),
                        ok=s.ok and s.action is not None,
                        is_reset=s.is_reset,
                    )
                    for s in self.steps
                ],
                step_idx,
                self.start_url,
                f.title,
            )
        f.title = self.redact(f.title)
        f.description = self.redact(f.description)
        f.actual = self.redact(f.actual)
        f.repro_steps = self.redact(f.repro_steps)
        if f.evidence.log_excerpt:
            f.evidence.log_excerpt = self.redact(f.evidence.log_excerpt)
        stored, is_new = self.findings.add(f)
        if is_new:
            await self.emit({"type": "finding", "finding": stored.model_dump()})
        elif stored is not f:
            await self.emit({"type": "finding_updated", "finding": stored.model_dump()})
        return stored, is_new

    # ---------------------------------------------------------------- prompt

    def _image_needed(self, obs: Observation, is_new: bool, step_no: int) -> bool:
        if not self.llm.supports_vision or not obs.screenshot:
            return False
        return is_new or obs.tree_hash != self._last_image_hash or step_no - self._last_image_step >= 5

    def _recent_steps_text(self) -> str:
        lines = []
        for s in self.steps[-self.cfg.recent_steps :]:
            if s.is_reset:
                lines.append(f"{s.index}. {s.description}")
                continue
            res = "ok" if s.ok else f"FAILED: {s.error}"
            extra = f" | detected: {'; '.join(s.oracle_hits[:3])}" if s.oracle_hits else ""
            why = f" — {s.reasoning}" if s.reasoning else ""
            lines.append(f"{s.index}. [{s.screen_name}] {s.description} → {res}{why}{extra}")
        return "\n".join(lines) or "(none yet)"

    def _findings_text(self) -> str:
        fs = self.findings.findings[-25:]
        if not fs:
            return "(none yet)"
        return "\n".join(f"- [{f.severity}/{f.category}] {f.title} (on {f.screen_name or f.url})" for f in fs)

    def _accounts_text(self) -> str:
        lines = []
        for a in self.app.test_accounts:
            bits = []
            if a.username_env:
                bits.append(f"{a.identifier_kind or 'username'} {{{{env:{a.username_env}}}}}")
            if a.password_env:
                bits.append(f"password {{{{env:{a.password_env}}}}}")
            if a.otp_env:
                bits.append(f"one-time code {{{{env:{a.otp_env}}}}}")
            if a.description:
                bits.append(f"({a.description})")
            head = (
                f"- {a.name}: SIGN UP for a new account with"
                if a.mode == "signup"
                else f"- {a.name}: log in with"
            )
            lines.append(f"{head} {', '.join(bits)}")
        if any(a.mode == "signup" for a in self.app.test_accounts):
            lines.append(
                "Accounts marked SIGN UP do not exist yet: open the sign-up screen and register them. "
                "Their values are unique to this run, so never reuse them in a later run."
            )
        return "\n".join(lines)

    def build_request(
        self, controller: Controller, obs: Observation, is_new: bool, step_no: int
    ) -> LLMRequest:
        system = (
            load_prompt("system_base") + "\n" + controller.system_prompt() + persona_text(self.cfg.persona)
        )
        if self.app.notes:
            system += f"\n## Notes about this app\n{self.app.notes}\n"
        b = self.budget_snapshot()
        caps = sorted(
            t
            for t in ACTION_TYPES
            if missing_capability(
                ActionAdapter.validate_python({"type": t, **_DUMMY.get(t, {})}), self.driver.capabilities
            )
            is None
        )
        allowed = self.app.allowed_hosts()
        known = [k.get("title", "") for k in self.cfg.known_issues][:20]
        attach = self._image_needed(obs, is_new, step_no)
        sections = [
            f"# Goal\n{controller.goal_text()}",
            f"# Budget\nStep {b['steps'] + 1} of {b['max_steps']} · {b['minutes']:.1f} of {b['max_minutes']} min · "
            f"${b['cost_usd']:.2f} of ${b['max_cost_usd']:.2f}",
            f"# App map\n{self.app_map.summary(obs.fingerprint, allowed if allowed else None)}",
            f"# Findings so far (already reported — do not re-report)\n{self._findings_text()}",
        ]
        if known:
            sections.append(
                "# Known non-issues (dismissed by a human as false positives — never report these)\n"
                + "\n".join(f"- {k}" for k in known)
            )
        sections.append(f"# Recent steps\n{self._recent_steps_text()}")
        if self.feedback:
            sections.append("# Feedback on your last turn\n" + "\n".join(f"- {m}" for m in self.feedback))
        accounts = self._accounts_text()
        screen = [
            f"Location: {obs.url or obs.activity or '?'}" + (f" · Title: {obs.title}" if obs.title else ""),
            "Screenshot: attached."
            if attach
            else "Screenshot: not attached (UI unchanged since last image).",
            "Available action types: " + ", ".join(caps),
        ]
        if allowed:
            screen.append("Allowed hosts: " + ", ".join(allowed))
        if accounts:
            screen.append("Test accounts (type placeholders verbatim):\n" + accounts)
        sections.append("# Current screen\n" + "\n".join(screen))
        if controller.mode != "scripted":
            ideas = suggest_attacks(obs.tree, obs.platform)
            if ideas:
                sections.append("# Attack ideas for this screen\n" + "\n".join(f"- {i}" for i in ideas))
        sections.append("# UI tree\n" + render_compact(obs.tree))
        text = self.redact("\n\n".join(sections))
        content: list[dict[str, Any]] = []
        if attach and obs.screenshot:
            content.append(
                {
                    "type": "image",
                    "source": {
                        "type": "base64",
                        "media_type": "image/png",
                        "data": base64.standard_b64encode(obs.screenshot).decode(),
                    },
                }
            )
            self._last_image_hash = obs.tree_hash
            self._last_image_step = step_no
        content.append({"type": "text", "text": text})
        from qa_agent.agent.tools import tools_for

        ctx = {
            "mode": controller.mode,
            "tree": obs.tree,
            "url": obs.url,
            "activity": obs.activity,
            "fingerprint": obs.fingerprint,
            "app_map": self.app_map,
            "allowed_hosts": allowed,
            "base_url": self.app.web.base_url if self.app.web else None,
            "accounts": [a.model_dump() for a in self.app.test_accounts],
            "capabilities": caps,
            "step": step_no,
            "max_steps": self.cfg.budgets.max_steps,
            "recent": [s.model_dump() for s in self.steps[-self.cfg.recent_steps :]],
            "feedback": list(self.feedback),
            "platform": obs.platform,
            "persona": self.cfg.persona,
            **controller.context(),
        }
        return LLMRequest(
            system=system,
            messages=[{"role": "user", "content": content}],
            tools=tools_for(controller.mode),
            max_tokens=4000,
            context=ctx,
        )

    # ---------------------------------------------------------------- guard

    async def _validate(self, raw: Any, obs: Observation) -> tuple[Any, UIElement | None, str | None]:
        """Parse + validate an action. Returns (action, element, rejection_reason)."""
        if isinstance(raw, str):
            # some models double-encode or return just the action type name
            try:
                parsed = json.loads(raw)
                raw = parsed if isinstance(parsed, dict) else {"type": raw}
            except Exception:
                raw = {"type": raw}
        if not isinstance(raw, dict):
            return None, None, f"action must be an object, got {type(raw).__name__}"
        raw = {k: v for k, v in (raw or {}).items() if v is not None}
        atype = raw.get("type")
        if atype not in ACTION_TYPES:
            return None, None, f"unknown action type {atype!r}"
        model_fields = _ACTION_FIELDS[atype]
        clean = {k: v for k, v in raw.items() if k in model_fields}
        try:
            action = ActionAdapter.validate_python(clean)
        except ValidationError as e:
            return None, None, f"invalid action: {e.errors()[0]['msg']}"
        cap = missing_capability(action, self.driver.capabilities)
        if cap:
            return None, None, f"the {self.driver.platform} driver does not support '{atype}' (needs {cap})"
        el = None
        eid = getattr(action, "element_id", None)
        if eid:
            el = find_element(obs.tree, eid)
            if el is None:
                return None, None, f"element {eid} is not on the current screen"
        if atype == "navigate" and self.app.web:
            from urllib.parse import urljoin

            url = action.url  # type: ignore[union-attr]
            full = (
                url
                if url.startswith(("http://", "https://"))
                else urljoin(self.app.web.base_url + "/", url.lstrip("/"))
            )
            if not host_allowed(full, self.app.allowed_hosts()):
                await self.emit(
                    {"type": "log", "level": "warning", "message": f"Blocked navigation to {full}"}
                )
                return None, None, f"navigation to {full} is outside the allowed hosts"
        reason = await self._destructive_guard(action, el, obs)
        if reason:
            return None, el, reason
        return action, el, None

    async def _destructive_guard(self, action: Any, el: UIElement | None, obs: Observation) -> str | None:
        rules = self.app.destructive
        if rules.mode == "allow":
            return None
        texts: list[str] = []
        is_press = action.type in ("tap", "long_press") or (
            action.type == "type" and getattr(action, "submit", False)
        )
        if el is not None and is_press:
            texts += [el.label, el.text]
        if action.type == "navigate":
            texts.append(action.url.replace("-", " ").replace("_", " ").replace("/", " "))
        hit = next((m for t in texts if t and (m := destructive_match(t, rules.keywords))), None)
        if not hit:
            return None
        desc = describe_action(action, obs.tree)
        if rules.mode == "skip" or self.cfg.headless_ci:
            await self.emit(
                {"type": "log", "level": "warning", "message": f"Skipped destructive action: {desc}"}
            )
            return f"'{desc}' looks destructive (matched '{hit}') and was skipped by the safety guard"
        req_id = uuid.uuid4().hex[:10]
        payload = {
            "id": req_id,
            "action": action.model_dump(),
            "description": desc,
            "keyword": hit,
            "screen": screen_name(obs.tree, obs.location),
            "step": len(self.steps) + 1,
        }
        await self.emit({"type": "approval_request", "request": payload})
        await self.status("awaiting_approval")
        approved = await self.control.request_approval(req_id, payload, rules.approval_timeout_s)
        await self.emit({"type": "approval_resolved", "id": req_id, "approved": approved})
        await self.status("running")
        if not approved:
            return f"a human denied the destructive action '{desc}'"
        return None

    # ---------------------------------------------------------------- one step

    async def step(self, controller: Controller) -> bool:
        """Run one iteration. Returns False when the phase should stop."""
        await self.control.checkpoint()
        if self.control.cancelled:
            return False
        if self.budget_exhausted():
            return False
        t0 = time.monotonic()
        step_no = len(self.steps) + 1
        obs = await self._observe()
        screen, is_new = self.app_map.record(obs)
        if self.prev_obs is not None and self.last_action is not None:
            self.app_map.add_transition(
                self.prev_obs.fingerprint,
                obs.fingerprint,
                describe_action(self.last_action, self.prev_obs.tree),
            )
        shot_rel = self._save_observation(step_no, obs)
        self.current_shot = shot_rel
        hits = await self._run_oracles(obs, is_new, step_no, shot_rel)
        if self._pending_reset:
            self._pending_reset = False
            await self.reset_app("recover after app crash")
            return True
        if is_new:
            await self.emit({"type": "app_map", "graph": self.app_map.graph()})

        rec = StepRecord(
            index=step_no,
            phase=self.phase,
            screenshot=shot_rel,
            tree_path=f"steps/{step_no:04d}.tree.json",
            tree_hash=obs.tree_hash,
            fingerprint=obs.fingerprint,
            screen_name=screen.name,
            url=obs.url or obs.activity,
            oracle_hits=[f.title for f in hits],
            finding_ids=[f.id for f in hits],
            test_case_id=self.current_test_case,
            checklist_item=self.current_item,
        )
        req = self.build_request(controller, obs, is_new, step_no)
        rec.image_sent = any(c.get("type") == "image" for c in req.messages[0]["content"])
        self.feedback = []
        try:
            resp = await self.llm.complete(req)
            self.llm_failures = 0
        except LLMError as e:
            self.llm_failures += 1
            rec.ok, rec.error, rec.description = False, str(e), "LLM call failed"
            await self._finish_step(rec, t0, None)
            if self.llm_failures >= MAX_LLM_FAILURES:
                raise RunAborted(f"LLM failed {self.llm_failures} times in a row: {e}") from e
            return True
        self._account(rec, resp)

        action_call: ToolCall | None = None
        for call in resp.tool_calls:
            if call.name == "report_finding":
                await self._llm_finding(call, obs, step_no, shot_rel, rec)
            elif call.name == "finish":
                self.finished = True
                self.finish_summary = str(call.input.get("summary", ""))[:2000]
            elif call.name == "perform_action" and action_call is None:
                action_call = call
            else:
                msg = controller.on_tool(call, self)
                if msg:
                    self.feedback.append(msg)

        if action_call is None:
            rec.description = "Finished" if self.finished else "No action chosen"
            rec.reasoning = self.redact(resp.text[:300])
            if not self.finished:
                self.idle += 1
                self.feedback.append("You did not call perform_action. Choose an action or call finish.")
            await self._finish_step(rec, t0, None)
            controller.on_step(self)
            return not self.finished and self.idle < MAX_IDLE and not controller.done()
        self.idle = 0
        rec.reasoning = self.redact(str(action_call.input.get("reasoning", ""))[:400])
        raw = action_call.input.get("action") or {}
        action, el, rejected = await self._validate(raw, obs)
        if rejected:
            rec.action = {k: v for k, v in raw.items() if v is not None} if isinstance(raw, dict) else None
            rec.ok, rec.error = False, f"rejected: {rejected}"
            rec.description = f"Rejected {raw.get('type', 'action') if isinstance(raw, dict) else 'action'}"
            self.feedback.append(f"Your last action was rejected: {rejected}.")
            await self._finish_step(rec, t0, None)
            self.prev_obs, self.last_action, self.last_element, self.last_result = obs, None, None, None
            controller.on_step(self)
            return not controller.done()
        rec.action = self.redact(action.model_dump())
        rec.description = self.redact(describe_action(action, obs.tree))
        if el is not None:
            rec.element = {"id": el.id, "label": el.name, "role": el.role, "bounds": el.bounds.model_dump()}
            self.app_map.mark_tried(obs.fingerprint, el)
        if action.type == "done":
            self.finished = True
            self.finish_summary = getattr(action, "reason", "")
            result = ActionResult(ok=True)
        else:
            try:
                result = await self.driver.act(action)
            except Exception as e:
                result = ActionResult(ok=False, error=f"{type(e).__name__}: {e}")
        rec.ok, rec.error = result.ok, result.error
        if not result.ok:
            self.feedback.append(f"Your last action failed: {result.error}")
        await self._finish_step(rec, t0, result)
        self.prev_obs, self.last_action, self.last_element, self.last_result = obs, action, el, result
        controller.on_step(self)
        return not self.finished and not controller.done()

    async def final_check(self) -> None:
        """Observe once more after the last action so its effects are checked by the oracles."""
        if self.last_action is None:
            return
        try:
            obs = await self.driver.observe()
        except Exception:
            return
        _screen, is_new = self.app_map.record(obs)
        if self.prev_obs is not None:
            self.app_map.add_transition(
                self.prev_obs.fingerprint,
                obs.fingerprint,
                describe_action(self.last_action, self.prev_obs.tree),
            )
        shot = self._save_observation(len(self.steps) + 1, obs, suffix="final")
        await self._run_oracles(obs, is_new, len(self.steps) + 1, shot)
        self.last_action = None

    # ---------------------------------------------------------------- helpers

    async def _run_oracles(
        self, obs: Observation, is_new: bool, step_no: int, shot_rel: str | None
    ) -> list[Finding]:
        ctx = OracleContext(
            obs=obs,
            prev_obs=self.prev_obs,
            app=self.app,
            settings=self.settings,
            step_index=step_no,
            is_new_screen=is_new,
            screenshot_path=shot_rel,
            last_action=self.last_action,
            last_action_element=self.last_element,
            last_result=self.last_result,
            driver=self.driver,
            llm=self.llm if self.cfg.visual_checks else None,
            state=self.oracle_state,
        )
        found = await run_oracles(self.oracles, ctx)
        for u in self.oracle_state.pop("extra_usage", []):
            self.usage = self.usage + u
        hits: list[Finding] = []
        for f in found:
            stored, is_new_f = await self._add_finding(f)
            if is_new_f:
                hits.append(stored)
                if stored.oracle in ("android_crash", "android_process_died", "android_anr"):
                    self._pending_reset = True
        return hits

    async def _llm_finding(
        self, call: ToolCall, obs: Observation, step_no: int, shot: str | None, rec: StepRecord
    ) -> None:
        i = call.input
        sev: Any = (
            i.get("severity") if i.get("severity") in ("critical", "major", "minor", "trivial") else "minor"
        )
        from qa_agent.reporting.findings import CATEGORIES

        cat: Any = i.get("category") if i.get("category") in CATEGORIES else "functional"
        el_info = None
        if i.get("element_id"):
            el = find_element(obs.tree, str(i["element_id"]))
            if el:
                el_info = {"id": el.id, "label": el.name, "role": el.role, "bounds": el.bounds.model_dump()}
        try:
            conf = float(i.get("confidence", 0.6))
        except (TypeError, ValueError):
            conf = 0.6
        f = Finding(
            title=str(i.get("title", "Untitled finding"))[:200],
            description=str(i.get("description", "")),
            severity=sev,
            category=cat,
            confidence=max(0.0, min(1.0, conf)),
            source="llm-judgment",
            oracle="llm",
            expected=str(i.get("expected", "")),
            actual=str(i.get("actual", "")),
            screen_fingerprint=obs.fingerprint,
            screen_name=screen_name(obs.tree, obs.location),
            url=obs.url or obs.activity,
            step_index=step_no,
            evidence=Evidence(screenshot=shot, url=obs.url or obs.activity, element=el_info),
        )
        stored, is_new = await self._add_finding(f)
        if is_new:
            rec.finding_ids.append(stored.id)
            rec.oracle_hits.append(f"LLM: {stored.title}")
        elif stored is f:
            self.feedback.append(f"Finding '{f.title}' matches a known non-issue and was not recorded.")

    def _account(self, rec: StepRecord, resp: LLMResponse) -> None:
        self.usage = self.usage + resp.usage
        rec.tokens_in = resp.usage.input_tokens + resp.usage.cache_read_tokens + resp.usage.cache_write_tokens
        rec.tokens_out = resp.usage.output_tokens
        rec.cost_usd = resp.usage.cost_usd

    async def _finish_step(self, rec: StepRecord, t0: float, result: ActionResult | None) -> None:
        rec.duration_ms = (time.monotonic() - t0) * 1000
        self.steps.append(rec)
        with (self.cfg.run_dir / "steps.jsonl").open("a", encoding="utf-8") as f:
            f.write(json.dumps(rec.model_dump(), default=str) + "\n")
        await self.emit({"type": "step", "step": rec.model_dump(), "budget": self.budget_snapshot()})

    def _save_observation(self, step_no: int, obs: Observation, suffix: str = "") -> str | None:
        name = f"{step_no:04d}{('-' + suffix) if suffix else ''}"
        d = self.cfg.run_dir / "steps"
        tree = self.redact([e.model_dump() for e in obs.tree])
        meta = {
            "url": obs.url,
            "activity": obs.activity,
            "title": obs.title,
            "viewport": obs.viewport,
            "fingerprint": obs.fingerprint,
            "logs": self.redact([log_.model_dump() for log_ in obs.logs]),
            "network": [n.model_dump() for n in obs.network],
            "perf": obs.perf,
            "tree": tree,
        }
        (d / f"{name}.tree.json").write_text(json.dumps(meta, default=str), encoding="utf-8")
        if obs.screenshot:
            (d / f"{name}.png").write_bytes(obs.screenshot)
            return f"steps/{name}.png"
        return None

    # ---------------------------------------------------------------- phase runner

    async def run_phase(self, controller: Controller, max_steps: int | None = None) -> str:
        """Run steps until the controller is done. Returns the stop reason."""
        self.finished = False
        self.idle = 0
        start_steps = self.action_steps
        while True:
            if max_steps is not None and self.action_steps - start_steps >= max_steps:
                return "phase step limit"
            if controller.done():
                return "controller done"
            cont = await self.step(controller)
            if self.control.cancelled:
                return "cancelled"
            reason = self.budget_exhausted()
            if reason:
                return reason
            if not cont:
                if self.finished:
                    return "finished"
                if self.idle >= MAX_IDLE:
                    return "agent idle"
                return "controller done"


def _rel(p: Path | None, base: Path) -> str | None:
    if p is None:
        return None
    try:
        return p.resolve().relative_to(base.resolve()).as_posix()
    except ValueError:
        return str(p)


# Minimal valid params per action type so capabilities can be computed generically.
_DUMMY: dict[str, dict[str, Any]] = {
    "type": {"element_id": "e1", "text": ""},
    "clear": {"element_id": "e1"},
    "navigate": {"url": "/"},
    "set_network": {"mode": "online"},
}


def _fields() -> dict[str, set[str]]:
    from qa_agent.drivers import base as b

    out: dict[str, set[str]] = {}
    for cls in (
        b.TapAction,
        b.TypeAction,
        b.ClearAction,
        b.ScrollAction,
        b.SwipeAction,
        b.LongPressAction,
        b.BackAction,
        b.WaitAction,
        b.NavigateAction,
        b.RefreshAction,
        b.RotateAction,
        b.BackgroundAppAction,
        b.SetNetworkAction,
        b.DoneAction,
    ):
        t = cls.model_fields["type"].default
        out[t] = set(cls.model_fields)
    return out


_ACTION_FIELDS = _fields()
