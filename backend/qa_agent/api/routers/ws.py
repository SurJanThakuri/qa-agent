"""Live run stream over WebSocket: a snapshot first, then every event as it happens."""

from __future__ import annotations

import asyncio
from typing import Any

from fastapi import APIRouter, HTTPException, WebSocket, WebSocketDisconnect
from sqlalchemy import select

from qa_agent.api.deps import require_ws_access
from qa_agent.db import repo
from qa_agent.db.models import App, FindingRow, Run, Step
from qa_agent.db.session import db_session

router = APIRouter()


def snapshot(run_id: str, manager: Any) -> dict[str, Any] | None:
    with db_session() as s:
        run = s.get(Run, run_id)
        if run is None:
            return None
        app = s.get(App, run.app_id)
        steps = [
            repo.step_dict(x)
            for x in s.scalars(select(Step).where(Step.run_id == run_id).order_by(Step.index))
        ]
        findings = [
            repo.finding_dict(f)
            for f in s.scalars(
                select(FindingRow).where(FindingRow.run_id == run_id).order_by(FindingRow.created_at)
            )
        ]
        d = repo.run_dict(run, app.name if app else None)
        d["active"] = manager.is_active(run_id)
        d["pending_approvals"] = manager.pending_approvals(run_id)
        graph = repo.load_app_map(s, run.app_id, run.platform).graph()
        return {"type": "snapshot", "run": d, "steps": steps, "findings": findings, "app_map": graph}


@router.websocket("/api/ws/runs/{run_id}")
async def run_stream(ws: WebSocket, run_id: str) -> None:
    try:
        await require_ws_access(ws)
    except HTTPException:
        return
    manager = ws.app.state.manager
    await ws.accept()
    q = manager.subscribe(run_id)  # subscribe before the snapshot so nothing is lost in between
    try:
        snap = snapshot(run_id, manager)
        if snap is None:
            await ws.send_json({"type": "error", "message": "run not found"})
            await ws.close()
            return
        await ws.send_json(snap)
        while True:
            try:
                event = await asyncio.wait_for(q.get(), timeout=15)
            except TimeoutError:
                await ws.send_json({"type": "ping"})
                continue
            await ws.send_json(event)
    except WebSocketDisconnect:
        pass
    except RuntimeError:
        pass
    except Exception:
        # Best-effort stream: never crash the server because a client/socket misbehaved.
        pass
    finally:
        manager.unsubscribe(run_id, q)
