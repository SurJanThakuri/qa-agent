from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from qa_agent.api.deps import current_user_id, get_db
from qa_agent.config import AppConfig
from qa_agent.db import repo
from qa_agent.db.models import App, FindingRow, Run

router = APIRouter(prefix="/api/apps", tags=["apps"])


def _validate(body: dict[str, Any]) -> AppConfig:
    try:
        cfg = AppConfig.model_validate(body)
    except ValidationError as e:
        raise HTTPException(422, detail=[{"loc": err["loc"], "msg": err["msg"]} for err in e.errors()]) from e
    if "web" in cfg.platforms and not cfg.web:
        raise HTTPException(
            422, detail=[{"loc": ["web"], "msg": "web platform needs a web config (base_url)"}]
        )
    if "android" in cfg.platforms and not cfg.android:
        raise HTTPException(422, detail=[{"loc": ["android"], "msg": "android platform needs package name"}])
    return cfg


def _get(db: Session, owner: str, app_id: str) -> App:
    app = db.get(App, app_id)
    if app is None or app.owner_id != owner:
        raise HTTPException(404, "app not found")
    return app


@router.get("")
def list_apps(db: Session = Depends(get_db), owner: str = Depends(current_user_id)) -> list[dict[str, Any]]:
    apps = db.scalars(select(App).where(App.owner_id == owner).order_by(App.name)).all()
    out = []
    for a in apps:
        d = repo.app_dict(a)
        d["run_count"] = len(db.scalars(select(Run.id).where(Run.app_id == a.id)).all())
        d["open_findings"] = len(
            db.scalars(
                select(FindingRow.id).where(
                    FindingRow.app_id == a.id, FindingRow.status.in_(["new", "confirmed"])
                )
            ).all()
        )
        out.append(d)
    return out


@router.post("", status_code=201)
def create_app_config(
    body: dict[str, Any], db: Session = Depends(get_db), owner: str = Depends(current_user_id)
) -> dict[str, Any]:
    cfg = _validate(body)
    if db.scalar(select(App).where(App.owner_id == owner, App.name == cfg.name)):
        raise HTTPException(409, f"an app named '{cfg.name}' already exists")
    try:
        app = repo.upsert_app(db, owner, cfg)
    except IntegrityError as e:
        raise HTTPException(409, "app already exists") from e
    return repo.app_dict(app)


@router.get("/{app_id}")
def get_app(
    app_id: str, db: Session = Depends(get_db), owner: str = Depends(current_user_id)
) -> dict[str, Any]:
    return repo.app_dict(_get(db, owner, app_id))


@router.put("/{app_id}")
def update_app(
    app_id: str, body: dict[str, Any], db: Session = Depends(get_db), owner: str = Depends(current_user_id)
) -> dict[str, Any]:
    app = _get(db, owner, app_id)
    cfg = _validate(body)
    clash = db.scalar(select(App).where(App.owner_id == owner, App.name == cfg.name, App.id != app.id))
    if clash:
        raise HTTPException(409, f"an app named '{cfg.name}' already exists")
    return repo.app_dict(repo.upsert_app(db, owner, cfg, app_id=app.id))


@router.delete("/{app_id}", status_code=204)
def delete_app(app_id: str, db: Session = Depends(get_db), owner: str = Depends(current_user_id)) -> None:
    db.delete(_get(db, owner, app_id))


@router.get("/{app_id}/app-map")
def app_map(
    app_id: str, platform: str = "web", db: Session = Depends(get_db), owner: str = Depends(current_user_id)
) -> dict[str, Any]:
    _get(db, owner, app_id)
    return repo.load_app_map(db, app_id, platform).graph()


@router.get("/{app_id}/known-issues")
def known(
    app_id: str, db: Session = Depends(get_db), owner: str = Depends(current_user_id)
) -> list[dict[str, Any]]:
    _get(db, owner, app_id)
    return repo.known_issues(db, app_id)
