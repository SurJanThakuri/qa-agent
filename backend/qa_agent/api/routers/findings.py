from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from qa_agent.api.deps import current_user_id, get_db
from qa_agent.db import repo
from qa_agent.db.models import App, FindingRow
from qa_agent.reporting.exporters.base import ExportError, bug_report_markdown, exporters_status, get_exporter
from qa_agent.reporting.findings import parse_severity_filter

router = APIRouter(prefix="/api/findings", tags=["findings"])


def _get(db: Session, owner: str, fid: str) -> FindingRow:
    row = db.get(FindingRow, fid)
    if row is None:
        raise HTTPException(404, "finding not found")
    app = db.get(App, row.app_id)
    if app is None or app.owner_id != owner:
        raise HTTPException(404, "finding not found")
    return row


@router.get("")
def list_findings(
    app_id: str | None = None,
    run_id: str | None = None,
    severity: str | None = None,
    category: str | None = None,
    status: str | None = None,
    source: str | None = None,
    q: str | None = None,
    limit: int = 500,
    db: Session = Depends(get_db),
    owner: str = Depends(current_user_id),
) -> list[dict[str, Any]]:
    app_ids = [a for (a,) in db.execute(select(App.id).where(App.owner_id == owner)).all()]
    stmt = select(FindingRow).where(FindingRow.app_id.in_(app_ids))
    if app_id:
        stmt = stmt.where(FindingRow.app_id == app_id)
    if run_id:
        stmt = stmt.where(FindingRow.run_id == run_id)
    if severity:
        stmt = stmt.where(FindingRow.severity.in_(parse_severity_filter(severity)))
    if category:
        stmt = stmt.where(FindingRow.category.in_(category.split(",")))
    if status:
        stmt = stmt.where(FindingRow.status.in_(status.split(",")))
    if source:
        stmt = stmt.where(FindingRow.source == source)
    if q:
        stmt = stmt.where(FindingRow.title.ilike(f"%{q}%"))
    rows = db.scalars(stmt.order_by(FindingRow.created_at.desc()).limit(min(limit, 2000))).all()
    names = {a.id: a.name for a in db.scalars(select(App).where(App.id.in_(app_ids)))}
    out = []
    for r in rows:
        d = repo.finding_dict(r)
        d["app_name"] = names.get(r.app_id)
        out.append(d)
    return out


@router.get("/exporters")
def exporters() -> list[dict[str, Any]]:
    return exporters_status()


@router.get("/{fid}")
def get_finding(
    fid: str, db: Session = Depends(get_db), owner: str = Depends(current_user_id)
) -> dict[str, Any]:
    return repo.finding_dict(_get(db, owner, fid))


class TriageIn(BaseModel):
    status: Literal["new", "confirmed", "dismissed", "fixed"]
    note: str | None = None


@router.patch("/{fid}")
def triage(
    fid: str, body: TriageIn, db: Session = Depends(get_db), owner: str = Depends(current_user_id)
) -> dict[str, Any]:
    row = _get(db, owner, fid)
    row.status = body.status
    if body.note is not None:
        row.triage_note = body.note
    data = dict(row.data or {})
    data["status"] = body.status
    row.data = data
    db.flush()
    return repo.finding_dict(row)


def _context(request: Request, row: FindingRow) -> dict[str, Any]:
    base = str(request.base_url).rstrip("/")
    ctx: dict[str, Any] = {"run_url": f"{base}/runs/{row.run_id}"}
    shot = (row.data or {}).get("evidence", {}).get("screenshot")
    if shot:
        ctx["screenshot_url"] = f"{base}/api/runs/{row.run_id}/artifacts/{shot}"
    return ctx


@router.get("/{fid}/markdown")
def markdown(
    fid: str, request: Request, db: Session = Depends(get_db), owner: str = Depends(current_user_id)
) -> dict[str, str]:
    row = _get(db, owner, fid)
    return {"markdown": bug_report_markdown(repo.finding_model(row), _context(request, row))}


@router.post("/{fid}/export/{target}")
async def export(
    fid: str,
    target: str,
    request: Request,
    db: Session = Depends(get_db),
    owner: str = Depends(current_user_id),
) -> dict[str, Any]:
    row = _get(db, owner, fid)
    try:
        exporter = get_exporter(target)
        res = await exporter.export(repo.finding_model(row), _context(request, row))
    except ExportError as e:
        raise HTTPException(400, str(e)) from e
    if res.ok and res.url:
        data = dict(row.data or {})
        data.setdefault("exports", []).append({"target": target, "url": res.url})
        row.data = data
    return res.model_dump()
