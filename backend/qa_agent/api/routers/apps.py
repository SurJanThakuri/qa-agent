from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from qa_agent import credentials
from qa_agent.api.deps import current_user_id, get_db
from qa_agent.config import AppConfig
from qa_agent.db import repo
from qa_agent.db.models import App, Credential, FindingRow, Run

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
    counts = dict(db.execute(select(Credential.app_id, func.count()).group_by(Credential.app_id)).all())
    out = []
    for a in apps:
        d = repo.app_dict(a)
        d["credential_count"] = int(counts.get(a.id, 0))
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


# ------------------------------------------------------------------ test logins


def _cred_dict(c: Credential) -> dict[str, Any]:
    names = credentials.active_env_names(c)
    return {
        "id": c.id,
        "app_id": c.app_id,
        "name": c.name,
        "mode": c.mode,
        "identifier_kind": c.identifier_kind,
        "identifier_masked": credentials.mask_identifier(c.identifier_kind, c.identifier),
        "identifier_is_pattern": credentials.is_pattern(c.identifier),
        "secret_kind": c.secret_kind,
        "has_secret": bool(c.secret),
        "notes": c.notes,
        "placeholders": {
            "identifier": names.identifier,
            "password": names.password,
            "otp": names.otp,
        },
        "created_at": c.created_at,
        "updated_at": c.updated_at,
    }


def _cred_clean(body: dict[str, Any], *, partial: bool = False) -> dict[str, Any]:
    out: dict[str, Any] = {}
    errors: list[dict[str, Any]] = []

    def text(key: str, *, required: bool, limit: int = 200, keep_on_empty: bool = False) -> None:
        if key not in body:
            if required and not partial:
                errors.append({"loc": [key], "msg": "required"})
            return
        value = body.get(key)
        value = "" if value is None else str(value).strip()
        if not value and keep_on_empty and partial:
            return  # e.g. editing a login without retyping the identifier
        if required and not value:
            errors.append({"loc": [key], "msg": "required"})
        elif len(value) > limit:
            errors.append({"loc": [key], "msg": f"must be at most {limit} characters"})
        else:
            out[key] = value

    def choice(key: str, allowed: tuple[str, ...], default: str) -> None:
        if key not in body:
            if not partial:
                out[key] = default
            return
        value = str(body.get(key) or "").strip()
        if value not in allowed:
            errors.append({"loc": [key], "msg": f"must be one of {', '.join(allowed)}"})
        else:
            out[key] = value

    text("name", required=True, limit=100)
    text("identifier", required=True, limit=200, keep_on_empty=True)
    text("notes", required=False, limit=500)
    choice("identifier_kind", credentials.IDENTIFIER_KINDS, "email")
    choice("secret_kind", credentials.SECRET_KINDS, "password")
    choice("mode", credentials.ACCOUNT_MODES, "login")
    if "secret" in body:
        out["secret"] = str(body.get("secret") or "").strip()
    if errors:
        raise HTTPException(422, detail=errors)
    return out


def _cred(db: Session, app_id: str, cred_id: str) -> Credential:
    c = db.get(Credential, cred_id)
    if c is None or c.app_id != app_id:
        raise HTTPException(404, "test login not found")
    return c


def _dupe_name(db: Session, app_id: str, name: str, exclude: str | None = None) -> None:
    q = select(Credential).where(Credential.app_id == app_id, Credential.name == name)
    if exclude:
        q = q.where(Credential.id != exclude)
    if db.scalar(q):
        raise HTTPException(409, f"this app already has a test login named '{name}'")


@router.get("/{app_id}/credentials")
def list_credentials(
    app_id: str, db: Session = Depends(get_db), owner: str = Depends(current_user_id)
) -> list[dict[str, Any]]:
    _get(db, owner, app_id)
    return [_cred_dict(c) for c in repo.credentials_for(db, app_id)]


@router.post("/{app_id}/credentials", status_code=201)
def create_credential(
    app_id: str, body: dict[str, Any], db: Session = Depends(get_db), owner: str = Depends(current_user_id)
) -> dict[str, Any]:
    _get(db, owner, app_id)
    data = _cred_clean(body)
    _dupe_name(db, app_id, str(data["name"]))
    c = Credential(app_id=app_id, **data)
    db.add(c)
    db.flush()
    return _cred_dict(c)


@router.put("/{app_id}/credentials/{cred_id}")
def update_credential(
    app_id: str,
    cred_id: str,
    body: dict[str, Any],
    db: Session = Depends(get_db),
    owner: str = Depends(current_user_id),
) -> dict[str, Any]:
    _get(db, owner, app_id)
    c = _cred(db, app_id, cred_id)
    data = _cred_clean(body, partial=True)
    if "name" in data:
        _dupe_name(db, app_id, str(data["name"]), exclude=c.id)
    for key, value in data.items():
        setattr(c, key, value)
    db.flush()
    return _cred_dict(c)


@router.delete("/{app_id}/credentials/{cred_id}", status_code=204)
def delete_credential(
    app_id: str, cred_id: str, db: Session = Depends(get_db), owner: str = Depends(current_user_id)
) -> None:
    _get(db, owner, app_id)
    db.delete(_cred(db, app_id, cred_id))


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
