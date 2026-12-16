from __future__ import annotations

import time
from collections import defaultdict
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from qa_agent import __version__
from qa_agent.api.deps import current_user_id, get_db, get_manager
from qa_agent.config import OVERRIDABLE, get_settings, update_settings
from qa_agent.db import repo
from qa_agent.db.models import App, FindingRow, Run
from qa_agent.runner.manager import RunManager

router = APIRouter(prefix="/api", tags=["misc"])


@router.get("/health")
def health(request: Request) -> dict[str, Any]:
    # auth_required drives the dashboard's token dialog: true only when this request would need a token
    # (i.e. the server has one set and the caller is not on this machine's loopback).
    from qa_agent.api.deps import is_trusted_local

    s = get_settings()
    guarded = bool(s.api_token.strip()) and not (s.token_local_bypass and is_trusted_local(request.headers))
    return {
        "status": "ok",
        "version": __version__,
        "auth_required": guarded,
        "api_key_present": s.anthropic_key_present,
        "openrouter_key_present": s.openrouter_key_present,
        "effective_llm": s.effective_llm,
    }


def _settings_dict() -> dict[str, Any]:
    s = get_settings()
    return {
        "api_key_present": s.anthropic_key_present,  # never the key itself
        "api_key_source": s.anthropic_key_source,
        "api_key_hint": s.anthropic_key_hint,
        "env_api_key_present": bool(s.env_api_key.strip()),
        "openrouter_key_present": s.openrouter_key_present,
        "openrouter_key_source": s.openrouter_key_source,
        "openrouter_key_hint": s.openrouter_key_hint,
        "openrouter_base_url": s.openrouter_base_url,
        "openrouter_model": s.openrouter_model,
        "model": s.model,
        "effort": s.effort,
        "llm": s.llm,
        "effective_llm": s.effective_llm,
        "default_max_steps": s.default_max_steps,
        "default_max_minutes": s.default_max_minutes,
        "default_max_cost_usd": s.default_max_cost_usd,
        "fail_on_severity": s.fail_on_severity,
        "theme": s.theme,
        "max_concurrent_runs": s.max_concurrent_runs,
        "data_dir": str(s.data_dir),
        "version": __version__,
        "overridable": list(OVERRIDABLE),
    }


@router.get("/settings")
def get_app_settings() -> dict[str, Any]:
    return _settings_dict()


@router.put("/settings")
def put_settings(body: dict[str, Any]) -> dict[str, Any]:
    try:
        update_settings(body)
    except ValidationError as e:
        raise HTTPException(422, detail=[{"loc": err["loc"], "msg": err["msg"]} for err in e.errors()]) from e
    return _settings_dict()


@router.get("/doctor")
def doctor() -> list[dict[str, Any]]:
    from qa_agent.doctor import run_checks

    return run_checks(include_slow=False)


@router.get("/overview")
def overview(
    db: Session = Depends(get_db),
    owner: str = Depends(current_user_id),
    mgr: RunManager = Depends(get_manager),
) -> dict[str, Any]:
    apps = {a.id: a.name for a in db.scalars(select(App).where(App.owner_id == owner))}
    runs = db.scalars(
        select(Run).where(Run.owner_id == owner).order_by(Run.created_at.desc()).limit(200)
    ).all()
    recent = []
    for r in runs[:10]:
        d = repo.run_dict(r, apps.get(r.app_id))
        d["active"] = mgr.is_active(r.id)
        recent.append(d)
    open_rows = db.scalars(
        select(FindingRow).where(
            FindingRow.app_id.in_(list(apps)), FindingRow.status.in_(["new", "confirmed"])
        )
    ).all()
    by_sev = {"critical": 0, "major": 0, "minor": 0, "trivial": 0}
    by_cat: dict[str, int] = defaultdict(int)
    for f in open_rows:
        by_sev[f.severity] = by_sev.get(f.severity, 0) + 1
        by_cat[f.category] += 1
    # pass-rate trend: scripted case results per day (last 14 days with data)
    days: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    for r in runs:
        for c in r.case_results or []:
            day = time.strftime("%Y-%m-%d", time.localtime(r.created_at))
            days[day][1] += 1
            if c.get("status") == "passed":
                days[day][0] += 1
    trend = [
        {"date": d, "passed": v[0], "total": v[1], "pass_rate": round(v[0] / v[1], 3) if v[1] else None}
        for d, v in sorted(days.items())[-14:]
    ]
    return {
        "recent_runs": recent,
        "open_findings_by_severity": by_sev,
        "open_findings_by_category": dict(by_cat),
        "pass_rate_trend": trend,
        "totals": {
            "apps": len(apps),
            "runs": len(runs),
            "active_runs": sum(1 for r in runs if mgr.is_active(r.id)),
            "open_findings": len(open_rows),
        },
        "settings": {
            "api_key_present": get_settings().anthropic_key_present,
            "openrouter_key_present": get_settings().openrouter_key_present,
            "effective_llm": get_settings().effective_llm,
        },
    }
