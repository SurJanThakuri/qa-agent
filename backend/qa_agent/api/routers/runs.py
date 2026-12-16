from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from qa_agent.api.deps import current_user_id, get_db, get_manager
from qa_agent.config import SUPPORTED_PLATFORMS, get_settings
from qa_agent.db import repo
from qa_agent.db.models import App, FindingRow, Run, Step
from qa_agent.runner.manager import RunManager

router = APIRouter(prefix="/api/runs", tags=["runs"])


class BudgetIn(BaseModel):
    max_steps: int | None = Field(default=None, ge=1, le=2000)
    max_minutes: float | None = Field(default=None, gt=0, le=600)
    max_cost_usd: float | None = Field(default=None, ge=0, le=500)


class RunCreate(BaseModel):
    app_id: str
    platform: Literal["web", "android", "ios"] = "web"
    mode: Literal["explore", "scripted", "hybrid"] = "explore"
    charter: str = ""
    test_case_ids: list[str] = Field(default_factory=list)
    tags: list[str] = Field(default_factory=list)
    suite: str | None = None
    budgets: BudgetIn = Field(default_factory=lambda: BudgetIn())
    persona: str | None = None
    llm: Literal["anthropic", "openrouter", "heuristic", "mock"] | None = None
    hybrid_explore_steps: int = Field(10, ge=0, le=500)
    headless_ci: bool = False


def _run(db: Session, owner: str, run_id: str) -> Run:
    run = db.get(Run, run_id)
    if run is None or run.owner_id != owner:
        raise HTTPException(404, "run not found")
    return run


def _dict(db: Session, run: Run, mgr: RunManager | None = None) -> dict[str, Any]:
    app = db.get(App, run.app_id)
    d = repo.run_dict(run, app.name if app else None)
    d["active"] = bool(mgr and mgr.is_active(run.id))
    d["pending_approvals"] = mgr.pending_approvals(run.id) if mgr else []
    counts = {"critical": 0, "major": 0, "minor": 0, "trivial": 0}
    for (sev,) in db.execute(select(FindingRow.severity).where(FindingRow.run_id == run.id)).all():
        counts[sev] = counts.get(sev, 0) + 1
    d["finding_counts"] = counts
    return d


@router.get("")
def list_runs(
    app_id: str | None = None,
    status: str | None = None,
    limit: int = 50,
    db: Session = Depends(get_db),
    owner: str = Depends(current_user_id),
    mgr: RunManager = Depends(get_manager),
) -> list[dict[str, Any]]:
    q = select(Run).where(Run.owner_id == owner)
    if app_id:
        q = q.where(Run.app_id == app_id)
    if status:
        q = q.where(Run.status == status)
    runs = db.scalars(q.order_by(Run.created_at.desc()).limit(min(limit, 500))).all()
    return [_dict(db, r, mgr) for r in runs]


@router.post("", status_code=201)
async def create_run(
    body: RunCreate,
    db: Session = Depends(get_db),
    owner: str = Depends(current_user_id),
    mgr: RunManager = Depends(get_manager),
) -> dict[str, Any]:
    app = db.get(App, body.app_id)
    if app is None or app.owner_id != owner:
        raise HTTPException(404, "app not found")
    if body.platform == "ios":
        raise HTTPException(422, "iOS support is coming soon")
    if body.platform not in SUPPORTED_PLATFORMS or body.platform not in app.platforms:
        raise HTTPException(422, f"app '{app.name}' is not configured for {body.platform}")
    ids = list(body.test_case_ids) + [f"tag:{t}" for t in body.tags]
    if body.suite:
        from qa_agent.db.models import SuiteRow

        suite = db.scalar(select(SuiteRow).where(SuiteRow.owner_id == owner, SuiteRow.name == body.suite))
        if suite is None:
            raise HTTPException(404, f"suite '{body.suite}' not found")
        ids += list(suite.case_ids) + [f"tag:{t}" for t in suite.tags]
    if body.mode in ("scripted", "hybrid") and not ids:
        raise HTTPException(422, "scripted and hybrid runs need test cases, tags or a suite")
    s = get_settings()
    run = Run(
        owner_id=owner,
        app_id=app.id,
        platform=body.platform,
        mode=body.mode,
        charter=body.charter,
        persona=body.persona or None,
        budgets=body.budgets.model_dump(exclude_none=True),
        test_case_ids=ids,
        hybrid_explore_steps=body.hybrid_explore_steps,
        llm=body.llm or s.effective_llm,
        headless_ci=body.headless_ci,
        source="dashboard",
    )
    db.add(run)
    db.commit()
    mgr.start(run.id)
    return _dict(db, run, mgr)


@router.get("/{run_id}")
def get_run(
    run_id: str,
    db: Session = Depends(get_db),
    owner: str = Depends(current_user_id),
    mgr: RunManager = Depends(get_manager),
) -> dict[str, Any]:
    return _dict(db, _run(db, owner, run_id), mgr)


@router.delete("/{run_id}", status_code=204)
def delete_run(
    run_id: str,
    db: Session = Depends(get_db),
    owner: str = Depends(current_user_id),
    mgr: RunManager = Depends(get_manager),
) -> None:
    run = _run(db, owner, run_id)
    if mgr.is_active(run_id):
        raise HTTPException(409, "cancel the run before deleting it")
    db.delete(run)


@router.get("/{run_id}/steps")
def steps(
    run_id: str, db: Session = Depends(get_db), owner: str = Depends(current_user_id)
) -> list[dict[str, Any]]:
    _run(db, owner, run_id)
    rows = db.scalars(select(Step).where(Step.run_id == run_id).order_by(Step.index)).all()
    return [repo.step_dict(r) for r in rows]


@router.get("/{run_id}/steps/{index}/tree")
def step_tree(
    run_id: str, index: int, db: Session = Depends(get_db), owner: str = Depends(current_user_id)
) -> dict[str, Any]:
    run = _run(db, owner, run_id)
    p = Path(run.run_dir) / "steps" / f"{index:04d}.tree.json"
    if not p.exists():
        raise HTTPException(404, "no UI tree for this step")
    return json.loads(p.read_text(encoding="utf-8"))  # type: ignore[no-any-return]


@router.get("/{run_id}/findings")
def run_findings(
    run_id: str, db: Session = Depends(get_db), owner: str = Depends(current_user_id)
) -> list[dict[str, Any]]:
    _run(db, owner, run_id)
    rows = db.scalars(
        select(FindingRow).where(FindingRow.run_id == run_id).order_by(FindingRow.created_at)
    ).all()
    return [repo.finding_dict(r) for r in rows]


@router.get("/{run_id}/app-map")
def run_app_map(
    run_id: str, db: Session = Depends(get_db), owner: str = Depends(current_user_id)
) -> dict[str, Any]:
    run = _run(db, owner, run_id)
    return repo.load_app_map(db, run.app_id, run.platform).graph()


@router.post("/{run_id}/{action}")
async def control(
    run_id: str,
    action: Literal["pause", "resume", "cancel"],
    db: Session = Depends(get_db),
    owner: str = Depends(current_user_id),
    mgr: RunManager = Depends(get_manager),
) -> dict[str, Any]:
    _run(db, owner, run_id)
    ok = await getattr(mgr, action)(run_id)
    if not ok:
        raise HTTPException(409, f"run is not active (cannot {action})")
    db.expire_all()
    return _dict(db, _run(db, owner, run_id), mgr)


class ApprovalIn(BaseModel):
    approved: bool


@router.post("/{run_id}/approvals/{request_id}")
def approve(
    run_id: str,
    request_id: str,
    body: ApprovalIn,
    db: Session = Depends(get_db),
    owner: str = Depends(current_user_id),
    mgr: RunManager = Depends(get_manager),
) -> dict[str, Any]:
    _run(db, owner, run_id)
    if not mgr.approve(run_id, request_id, body.approved):
        raise HTTPException(404, "no pending approval with this id")
    return {"ok": True, "approved": body.approved}


@router.get("/{run_id}/artifacts/{path:path}")
def artifact(
    run_id: str, path: str, db: Session = Depends(get_db), owner: str = Depends(current_user_id)
) -> FileResponse:
    run = _run(db, owner, run_id)
    base = Path(run.run_dir).resolve()
    target = (base / path).resolve()
    if not target.is_relative_to(base) or not target.is_file():
        raise HTTPException(404, "artifact not found")
    return FileResponse(target)
