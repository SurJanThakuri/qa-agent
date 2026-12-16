"""Data-access helpers shared by the API, the runner and the CLI."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from qa_agent import credentials
from qa_agent.agent.app_map import AppMap
from qa_agent.agent.scripted import TestCase, load_suites, load_test_cases, parse_test_case
from qa_agent.config import AppConfig
from qa_agent.db.models import (
    App,
    AppMapRow,
    Credential,
    FindingRow,
    ReportRow,
    Run,
    Step,
    SuiteRow,
    TestCaseRow,
)
from qa_agent.reporting.findings import Finding


def app_config(app: App, s: Session | None = None) -> AppConfig:
    cfg = AppConfig.model_validate({**app.config, "name": app.name})
    if s is not None:
        cfg.test_accounts.extend(credentials.to_test_accounts(credentials_for(s, app.id)))
    return cfg


def credentials_for(s: Session, app_id: str) -> list[Credential]:
    return list(
        s.scalars(select(Credential).where(Credential.app_id == app_id).order_by(Credential.created_at)).all()
    )


def app_dict(app: App) -> dict[str, Any]:
    return {
        "id": app.id,
        "name": app.name,
        "description": app.description,
        "platforms": app.platforms,
        "config": app.config,
        "owner_id": app.owner_id,
        "created_at": app.created_at,
        "updated_at": app.updated_at,
    }


def upsert_app(s: Session, owner_id: str, cfg: AppConfig, app_id: str | None = None) -> App:
    app = (
        s.get(App, app_id)
        if app_id
        else s.scalar(select(App).where(App.owner_id == owner_id, App.name == cfg.name))
    )
    data = cfg.model_dump(mode="json")
    if app is None:
        app = App(owner_id=owner_id, name=cfg.name)
        s.add(app)
    app.name = cfg.name
    app.description = cfg.description
    app.platforms = list(cfg.platforms)
    app.config = data
    s.flush()
    return app


def find_app(s: Session, owner_id: str, ref: str) -> App | None:
    return s.get(App, ref) or s.scalar(select(App).where(App.owner_id == owner_id, App.name == ref))


def known_issues(s: Session, app_id: str) -> list[dict[str, Any]]:
    rows = s.scalars(
        select(FindingRow).where(FindingRow.app_id == app_id, FindingRow.status == "dismissed")
    ).all()
    seen: set[str] = set()
    out = []
    for r in rows:
        key = r.dedupe_key or r.title
        if key in seen:
            continue
        seen.add(key)
        out.append(
            {"title": r.title, "category": r.category, "dedupe_key": r.dedupe_key, "note": r.triage_note}
        )
    return out


def load_app_map(s: Session, app_id: str, platform: str) -> AppMap:
    row = s.get(AppMapRow, (app_id, platform))
    if row is None or not row.data:
        return AppMap()
    try:
        return AppMap.model_validate(row.data)
    except Exception:
        return AppMap()


def save_app_map(s: Session, app_id: str, platform: str, m: AppMap) -> None:
    row = s.get(AppMapRow, (app_id, platform))
    data = m.model_dump(mode="json")
    if row is None:
        s.add(AppMapRow(app_id=app_id, platform=platform, data=data))
    else:
        row.data = data


def run_dict(run: Run, app_name: str | None = None) -> dict[str, Any]:
    return {
        "id": run.id,
        "app_id": run.app_id,
        "app_name": app_name,
        "platform": run.platform,
        "mode": run.mode,
        "status": run.status,
        "charter": run.charter,
        "persona": run.persona,
        "budgets": run.budgets,
        "test_case_ids": run.test_case_ids,
        "hybrid_explore_steps": run.hybrid_explore_steps,
        "llm": run.llm,
        "model": run.model,
        "headless_ci": run.headless_ci,
        "source": run.source,
        "created_at": run.created_at,
        "started_at": run.started_at,
        "finished_at": run.finished_at,
        "summary": run.summary,
        "stop_reason": run.stop_reason,
        "error": run.error,
        "stats": run.stats,
        "case_results": run.case_results,
        "artifacts": run.artifacts,
        "environment": run.environment,
    }


def finding_dict(row: FindingRow) -> dict[str, Any]:
    d = dict(row.data or {})
    d.update(
        {
            "id": row.id,
            "run_id": row.run_id,
            "app_id": row.app_id,
            "title": row.title,
            "severity": row.severity,
            "category": row.category,
            "confidence": row.confidence,
            "source": row.source,
            "status": row.status,
            "triage_note": row.triage_note,
            "created_at": row.created_at,
            "updated_at": row.updated_at,
        }
    )
    return d


def finding_model(row: FindingRow) -> Finding:
    d = finding_dict(row)
    return Finding.model_validate({k: v for k, v in d.items() if k in Finding.model_fields})


def step_dict(step: Step) -> dict[str, Any]:
    return dict(step.data or {})


def report_dict(r: ReportRow) -> dict[str, Any]:
    return {
        "id": r.id,
        "run_id": r.run_id,
        "type": r.type,
        "format": r.format,
        "created_at": r.created_at,
        "filename": Path(r.path).name,
    }


# ------------------------------------------------------------------ test cases


def case_dict(row: TestCaseRow) -> dict[str, Any]:
    return {
        "id": row.id,
        "case_id": row.case_id,
        "title": row.title,
        "yaml": row.yaml,
        "tags": row.tags,
        "platforms": row.platforms,
        "source": row.source,
        "path": row.path,
        "updated_at": row.updated_at,
    }


def upsert_case(
    s: Session,
    owner_id: str,
    yaml_text: str,
    source: str = "dashboard",
    path: str | None = None,
    row_id: str | None = None,
) -> TestCaseRow:
    tc = parse_test_case(yaml_text)
    row = s.get(TestCaseRow, row_id) if row_id else None
    if row is None:
        row = s.scalar(
            select(TestCaseRow).where(TestCaseRow.owner_id == owner_id, TestCaseRow.case_id == tc.id)
        )
    if row is None:
        row = TestCaseRow(owner_id=owner_id, case_id=tc.id, title=tc.title, yaml=yaml_text)
        s.add(row)
    row.case_id = tc.id
    row.title = tc.title
    row.yaml = yaml_text
    row.tags = tc.tags
    row.platforms = list(tc.platforms)
    row.source = source
    if path is not None:
        row.path = path
    s.flush()
    return row


def sync_cases_from_folder(s: Session, owner_id: str, directory: Path) -> dict[str, Any]:
    """Load YAML cases + suites from ``test_cases/``. Invalid files are reported, not fatal."""
    loaded, errors = 0, []
    for p in sorted(directory.rglob("*.y*ml")) if directory.exists() else []:
        if p.name.startswith("_") or p.name.startswith("suites."):
            continue
        try:
            upsert_case(s, owner_id, p.read_text(encoding="utf-8"), source="file", path=str(p))
            loaded += 1
        except Exception as e:
            errors.append({"path": str(p), "error": str(e)})
    suites = 0
    if directory.exists():
        for suite in load_suites(directory):
            row = s.scalar(select(SuiteRow).where(SuiteRow.owner_id == owner_id, SuiteRow.name == suite.name))
            if row is None:
                row = SuiteRow(owner_id=owner_id, name=suite.name)
                s.add(row)
            row.description = suite.description
            row.case_ids = suite.case_ids
            row.tags = suite.tags
            row.platform = suite.platform
            suites += 1
    return {"loaded": loaded, "suites": suites, "errors": errors}


def all_cases(s: Session, owner_id: str) -> list[TestCase]:
    rows = s.scalars(select(TestCaseRow).where(TestCaseRow.owner_id == owner_id)).all()
    out = []
    for r in rows:
        try:
            out.append(parse_test_case(r.yaml))
        except Exception:
            continue
    return out


__all__ = ["load_test_cases"]
