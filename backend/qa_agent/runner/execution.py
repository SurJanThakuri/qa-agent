"""Execute one persisted run end to end: build driver/LLM/session, run phases, persist every event.

Used by the API's background ``RunManager`` and by the CLI (same DB, so CLI runs show up in the dashboard).
"""

from __future__ import annotations

import logging
import time
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

from sqlalchemy import select

from qa_agent import credentials
from qa_agent.agent.explorer import run_exploration
from qa_agent.agent.llm import LLMClient, LLMError, create_llm
from qa_agent.agent.loop import AgentSession, RunAborted, RunControl, SessionConfig
from qa_agent.agent.scripted import TestCase, run_test_case, select_cases
from qa_agent.config import SUPPORTED_PLATFORMS, Budgets, get_settings
from qa_agent.db import repo
from qa_agent.db.models import App, FindingRow, Run, Step
from qa_agent.db.session import db_session
from qa_agent.drivers import create_driver
from qa_agent.drivers.base import DriverUnavailableError

log = logging.getLogger(__name__)
Broadcast = Callable[[str, dict[str, Any]], Awaitable[None]]

TERMINAL = {"completed", "failed", "cancelled", "error"}


class EventPersister:
    """Event sink: persists steps/findings/status to the DB, then broadcasts."""

    def __init__(self, run_id: str, app_id: str, broadcast: Broadcast | None) -> None:
        self.run_id = run_id
        self.app_id = app_id
        self.broadcast = broadcast
        self.pending_approvals: dict[str, dict[str, Any]] = {}

    async def __call__(self, event: dict[str, Any]) -> None:
        t = event.get("type")
        with db_session() as s:
            run = s.get(Run, self.run_id)
            if run is None:
                return
            if t == "step":
                st = event["step"]
                s.add(
                    Step(
                        run_id=self.run_id,
                        index=st["index"],
                        phase=st.get("phase", "explore"),
                        description=st.get("description", ""),
                        ok=bool(st.get("ok", True)),
                        screenshot=st.get("screenshot"),
                        data=st,
                    )
                )
                if event.get("budget"):
                    run.stats = {**(run.stats or {}), **event["budget"]}
            elif t in ("finding", "finding_updated"):
                f = event["finding"]
                row = s.get(FindingRow, f["id"])
                if row is None:
                    row = FindingRow(
                        id=f["id"],
                        run_id=self.run_id,
                        app_id=self.app_id,
                        title=f["title"],
                        severity=f["severity"],
                        category=f["category"],
                    )
                    s.add(row)
                row.title = f["title"]
                row.severity = f["severity"]
                row.category = f["category"]
                row.confidence = f.get("confidence", 0.8)
                row.source = f.get("source", "deterministic")
                row.dedupe_key = f.get("dedupe_key")
                row.data = f
            elif t == "status":
                if run.status not in TERMINAL:
                    run.status = event["status"]
            elif t == "case_result":
                run.case_results = [*(run.case_results or []), event["result"]]
            elif t == "artifacts":
                run.artifacts = {k: v for k, v in event.items() if k != "type" and v}
            elif t == "approval_request":
                self.pending_approvals[event["request"]["id"]] = event["request"]
            elif t == "approval_resolved":
                self.pending_approvals.pop(event["id"], None)
        if self.broadcast:
            await self.broadcast(self.run_id, event)


def _budgets(run: Run, app_budgets: Budgets) -> Budgets:
    b = app_budgets.model_copy()
    for k in ("max_steps", "max_minutes", "max_cost_usd"):
        if run.budgets.get(k) is not None:
            setattr(b, k, run.budgets[k])
    return b


def resolve_cases(owner_id: str, run: Run) -> list[TestCase]:
    with db_session() as s:
        cases = repo.all_cases(s, owner_id)
    ids = [i for i in run.test_case_ids if not str(i).startswith("tag:")]
    tags = [str(i)[4:] for i in run.test_case_ids if str(i).startswith("tag:")]
    picked = select_cases(cases, ids=ids or None, tags=tags or None, platform=run.platform)
    order = {cid: n for n, cid in enumerate(ids)}
    return sorted(picked, key=lambda c: order.get(c.id, 10_000))


async def execute_run(
    run_id: str,
    control: RunControl | None = None,
    broadcast: Broadcast | None = None,
    llm: LLMClient | None = None,
    persister_hook: Callable[[EventPersister], None] | None = None,
) -> str:
    """Run to completion. Returns the final status."""
    settings = get_settings()
    control = control or RunControl()
    with db_session() as s:
        run = s.get(Run, run_id)
        if run is None:
            raise ValueError(f"run {run_id} not found")
        app = s.get(App, run.app_id)
        assert app is not None
        cfg = repo.app_config(app, s)
        creds = repo.credentials_for(s, app.id)
        run_secrets = credentials.build_run_secrets(creds, run.id)
        known = repo.known_issues(s, app.id)
        app_map = repo.load_app_map(s, app.id, run.platform)
        run_dir = Path(settings.runs_dir) / run.id
        run.run_dir = str(run_dir)
        run.status = "starting"
        run.started_at = time.time()
        owner_id = run.owner_id
        mode, platform = run.mode, run.platform
        budgets = _budgets(run, cfg.budgets)
        charter, persona, headless_ci = run.charter, run.persona, run.headless_ci
        hybrid_steps = run.hybrid_explore_steps
        run_snapshot = Run(test_case_ids=list(run.test_case_ids), platform=run.platform)
        llm_kind = run.llm
    persister = EventPersister(run_id, app.id, broadcast)
    if persister_hook:
        persister_hook(persister)
    status, error, summary, stop_reason = "error", None, "", ""
    session: AgentSession | None = None
    try:
        if platform not in SUPPORTED_PLATFORMS:
            raise DriverUnavailableError(f"{platform} support is planned but not implemented yet")
        if platform not in cfg.platforms:
            raise DriverUnavailableError(f"App '{cfg.name}' is not configured for {platform}")
        llm = llm or create_llm(llm_kind)
        with db_session() as s:
            r = s.get(Run, run_id)
            assert r is not None
            r.model = getattr(llm, "model", "")
        cases: list[TestCase] = []
        if mode in ("scripted", "hybrid"):
            cases = resolve_cases(owner_id, run_snapshot)
            if not cases:
                raise ValueError("No test cases matched this run (check ids/tags and platform).")
        driver = create_driver(
            platform,
            run_dir=run_dir,
            headless=settings.headless,
            secret_names=cfg.secret_env_names(),
            secret_values=run_secrets.values,
        )
        session = AgentSession(
            driver,
            llm,
            cfg,
            SessionConfig(
                budgets=budgets,
                run_dir=run_dir,
                headless_ci=headless_ci,
                persona=persona,
                known_issues=known,
                visual_checks=getattr(llm, "supports_vision", False),
            ),
            sink=persister,
            control=control,
            app_map=app_map,
            settings=settings,
            secret_values=run_secrets.values,
        )
        await session.start()
        with db_session() as s:
            r = s.get(Run, run_id)
            assert r is not None
            r.environment = session.environment
        if mode == "explore":
            stop_reason = await run_exploration(session, charter)
            await session.final_check()
        else:
            results = []
            for tc in cases:
                if control.cancelled or session.budget_exhausted():
                    break
                if mode == "hybrid" and not tc.explore_after:
                    tc = tc.model_copy(update={"explore_after": hybrid_steps})
                results.append(await run_test_case(session, tc))
            stop_reason = session.budget_exhausted() or (
                "cancelled" if control.cancelled else "all test cases executed"
            )
            if (
                mode == "hybrid"
                and charter.strip()
                and not control.cancelled
                and not session.budget_exhausted()
            ):
                stop_reason = await run_exploration(session, charter)
                await session.final_check()
            if any(r.status != "passed" for r in results) and not control.cancelled:
                summary = f"{sum(r.status == 'passed' for r in results)}/{len(results)} test cases passed."
            elif results:
                summary = f"All {len(results)} test cases passed."
        summary = (session.finish_summary or summary or f"Stopped: {stop_reason}").strip()
        status = "cancelled" if control.cancelled else "completed"
    except (DriverUnavailableError, LLMError, ValueError) as e:
        error = str(e)
        status = "error"
    except RunAborted as e:
        error = str(e)
        status = "failed"
    except Exception as e:  # pragma: no cover - unexpected
        log.exception("run %s crashed", run_id)
        error = f"{type(e).__name__}: {e}"
        status = "error"
    finally:
        if session is not None:
            await session.stop()
    with db_session() as s:
        r = s.get(Run, run_id)
        assert r is not None
        r.status = status
        r.error = error
        r.finished_at = time.time()
        r.summary = summary
        r.stop_reason = stop_reason
        if session is not None:
            stats = {**(r.stats or {}), **session.budget_snapshot()}
            stats["findings"] = session.findings.counts()
            stats["findings_total"] = len(session.findings.findings)
            stats["suppressed_known"] = len(session.findings.suppressed)
            stats["oracle_errors"] = session.oracle_state.get("oracle_errors", [])[:20]
            r.stats = stats
            repo.save_app_map(s, r.app_id, r.platform, session.app_map)
    event = {"type": "run_finished", "status": status, "error": error, "summary": summary}
    if broadcast:
        await broadcast(run_id, event)
    return status


def run_exit_code(run_id: str, fail_on: str) -> int:
    """CI exit code: 0 ok, 1 failed cases or findings >= threshold, 2 run error."""
    from qa_agent.reporting.findings import severity_at_least

    with db_session() as s:
        run = s.get(Run, run_id)
        assert run is not None
        if run.status in ("error", "failed"):
            return 2
        if any(c.get("status") != "passed" for c in run.case_results or []):
            return 1
        rows = s.scalars(select(FindingRow).where(FindingRow.run_id == run_id)).all()
        if fail_on != "none" and any(
            severity_at_least(r.severity, fail_on) and r.status != "dismissed" for r in rows
        ):
            return 1
    return 0
