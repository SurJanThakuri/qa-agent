"""Background run execution with a concurrency limit, live event fan-out and run controls."""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field
from typing import Any

from qa_agent.agent.loop import RunControl
from qa_agent.config import get_settings
from qa_agent.db.models import Run
from qa_agent.db.session import db_session
from qa_agent.runner.execution import EventPersister, execute_run

log = logging.getLogger(__name__)


@dataclass
class RunHandle:
    run_id: str
    control: RunControl = field(default_factory=RunControl)
    task: asyncio.Task[str] | None = None
    persister: EventPersister | None = None


class RunManager:
    def __init__(self, max_concurrent: int | None = None) -> None:
        self.max_concurrent = max_concurrent or get_settings().max_concurrent_runs
        self._sem = asyncio.Semaphore(self.max_concurrent)
        self.handles: dict[str, RunHandle] = {}
        self.subscribers: dict[str, set[asyncio.Queue[dict[str, Any]]]] = {}

    # ------------------------------------------------------------ pub/sub

    def subscribe(self, run_id: str) -> asyncio.Queue[dict[str, Any]]:
        q: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=1000)
        self.subscribers.setdefault(run_id, set()).add(q)
        return q

    def unsubscribe(self, run_id: str, q: asyncio.Queue[dict[str, Any]]) -> None:
        self.subscribers.get(run_id, set()).discard(q)

    async def broadcast(self, run_id: str, event: dict[str, Any]) -> None:
        for q in list(self.subscribers.get(run_id, ())):
            try:
                q.put_nowait(event)
            except asyncio.QueueFull:
                pass

    # ------------------------------------------------------------ lifecycle

    def start(self, run_id: str) -> RunHandle:
        h = RunHandle(run_id)
        self.handles[run_id] = h

        def hook(p: EventPersister) -> None:
            h.persister = p

        async def runner() -> str:
            await self.broadcast(run_id, {"type": "status", "status": "queued"})
            async with self._sem:
                if h.control.cancelled:
                    with db_session() as s:
                        r = s.get(Run, run_id)
                        if r is not None:
                            r.status = "cancelled"
                    await self.broadcast(run_id, {"type": "run_finished", "status": "cancelled"})
                    return "cancelled"
                return await execute_run(run_id, h.control, self.broadcast, persister_hook=hook)

        h.task = asyncio.create_task(runner(), name=f"run-{run_id}")
        h.task.add_done_callback(lambda t: self._done(run_id, t))
        return h

    def _done(self, run_id: str, task: asyncio.Task[str]) -> None:
        if not task.cancelled() and task.exception():
            log.error("run %s failed: %s", run_id, task.exception())

    def get(self, run_id: str) -> RunHandle | None:
        return self.handles.get(run_id)

    def is_active(self, run_id: str) -> bool:
        h = self.handles.get(run_id)
        return bool(h and h.task and not h.task.done())

    async def pause(self, run_id: str) -> bool:
        h = self.handles.get(run_id)
        if not h or not self.is_active(run_id):
            return False
        h.control.pause()
        self._set_status(run_id, "paused")
        await self.broadcast(run_id, {"type": "status", "status": "paused"})
        return True

    async def resume(self, run_id: str) -> bool:
        h = self.handles.get(run_id)
        if not h or not self.is_active(run_id):
            return False
        h.control.resume()
        self._set_status(run_id, "running")
        await self.broadcast(run_id, {"type": "status", "status": "running"})
        return True

    async def cancel(self, run_id: str) -> bool:
        h = self.handles.get(run_id)
        if not h or not self.is_active(run_id):
            return False
        h.control.cancel()
        await self.broadcast(run_id, {"type": "status", "status": "cancelling"})
        return True

    def approve(self, run_id: str, request_id: str, approved: bool) -> bool:
        h = self.handles.get(run_id)
        return bool(h and h.control.resolve_approval(request_id, approved))

    def pending_approvals(self, run_id: str) -> list[dict[str, Any]]:
        h = self.handles.get(run_id)
        return list(h.control.pending.values()) if h else []

    def _set_status(self, run_id: str, status: str) -> None:
        with db_session() as s:
            r = s.get(Run, run_id)
            if r is not None and r.status not in ("completed", "failed", "cancelled", "error"):
                r.status = status

    async def shutdown(self) -> None:
        for h in self.handles.values():
            h.control.cancel()
        tasks = [h.task for h in self.handles.values() if h.task and not h.task.done()]
        if tasks:
            await asyncio.wait(tasks, timeout=20)


def mark_orphaned_runs() -> None:
    """Runs left 'running' by a previous process can't continue: mark them as errors on startup."""
    from sqlalchemy import select

    with db_session() as s:
        for r in s.scalars(
            select(Run).where(
                Run.status.in_(["queued", "starting", "running", "paused", "awaiting_approval"]),
                Run.source == "dashboard",
            )
        ):
            r.status = "error"
            r.error = "The server restarted while this run was in progress."
