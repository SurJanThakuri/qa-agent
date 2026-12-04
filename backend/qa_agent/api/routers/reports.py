from __future__ import annotations

from pathlib import Path
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse, HTMLResponse
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from qa_agent.api.deps import current_user_id, get_db
from qa_agent.db import repo
from qa_agent.db.models import ReportRow, Run

router = APIRouter(prefix="/api", tags=["reports"])

MEDIA = {"html": "text/html", "md": "text/markdown", "pdf": "application/pdf"}


class ReportIn(BaseModel):
    type: Literal["bug", "execution", "a11y", "release"]
    format: Literal["html", "md", "pdf"] = "html"


def _run(db: Session, owner: str, run_id: str) -> Run:
    run = db.get(Run, run_id)
    if run is None or run.owner_id != owner:
        raise HTTPException(404, "run not found")
    return run


def _report(db: Session, owner: str, rid: str) -> ReportRow:
    r = db.get(ReportRow, rid)
    if r is None:
        raise HTTPException(404, "report not found")
    _run(db, owner, r.run_id)
    return r


@router.post("/runs/{run_id}/reports", status_code=201)
async def create_report(
    run_id: str, body: ReportIn, db: Session = Depends(get_db), owner: str = Depends(current_user_id)
) -> dict[str, Any]:
    from qa_agent.reporting.generate import generate_report

    run = _run(db, owner, run_id)
    if run.status in ("queued", "starting"):
        raise HTTPException(409, "the run has not started yet")
    row = await generate_report(run_id, body.type, body.format)
    return repo.report_dict(row)


@router.get("/reports")
def list_reports(
    run_id: str | None = None, db: Session = Depends(get_db), owner: str = Depends(current_user_id)
) -> list[dict[str, Any]]:
    run_ids = [r for (r,) in db.execute(select(Run.id).where(Run.owner_id == owner)).all()]
    stmt = select(ReportRow).where(ReportRow.run_id.in_(run_ids))
    if run_id:
        stmt = stmt.where(ReportRow.run_id == run_id)
    return [repo.report_dict(r) for r in db.scalars(stmt.order_by(ReportRow.created_at.desc()).limit(200))]


@router.get("/reports/{rid}/download")
def download(rid: str, db: Session = Depends(get_db), owner: str = Depends(current_user_id)) -> FileResponse:
    r = _report(db, owner, rid)
    p = Path(r.path)
    if not p.exists():
        raise HTTPException(404, "report file missing")
    return FileResponse(p, media_type=MEDIA[r.format], filename=p.name)


@router.get("/reports/{rid}/view", response_class=HTMLResponse)
def view(rid: str, db: Session = Depends(get_db), owner: str = Depends(current_user_id)) -> HTMLResponse:
    r = _report(db, owner, rid)
    p = Path(r.path)
    if r.format != "html" or not p.exists():
        raise HTTPException(404, "only HTML reports can be viewed inline")
    return HTMLResponse(p.read_text(encoding="utf-8"))


@router.delete("/reports/{rid}", status_code=204)
def delete_report(rid: str, db: Session = Depends(get_db), owner: str = Depends(current_user_id)) -> None:
    r = _report(db, owner, rid)
    Path(r.path).unlink(missing_ok=True)
    db.delete(r)
