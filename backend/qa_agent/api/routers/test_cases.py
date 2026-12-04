from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from qa_agent.agent.scripted import TestCaseError, parse_test_case
from qa_agent.api.deps import current_user_id, get_db
from qa_agent.config import get_settings
from qa_agent.db import repo
from qa_agent.db.models import SuiteRow, TestCaseRow

router = APIRouter(prefix="/api", tags=["test cases"])


class YamlIn(BaseModel):
    yaml: str


def _get(db: Session, owner: str, row_id: str) -> TestCaseRow:
    row = db.get(TestCaseRow, row_id)
    if row is None or row.owner_id != owner:
        raise HTTPException(404, "test case not found")
    return row


@router.get("/test-cases")
def list_cases(
    tag: str | None = None,
    platform: str | None = None,
    db: Session = Depends(get_db),
    owner: str = Depends(current_user_id),
) -> list[dict[str, Any]]:
    rows = db.scalars(
        select(TestCaseRow).where(TestCaseRow.owner_id == owner).order_by(TestCaseRow.case_id)
    ).all()
    out = []
    for r in rows:
        if tag and tag.lower() not in r.tags:
            continue
        if platform and platform not in r.platforms:
            continue
        out.append(repo.case_dict(r))
    return out


@router.post("/test-cases/validate")
def validate(body: YamlIn) -> dict[str, Any]:
    try:
        tc = parse_test_case(body.yaml)
    except TestCaseError as e:
        return {"valid": False, "errors": [{"message": str(e), "line": e.line}], "parsed": None}
    return {"valid": True, "errors": [], "parsed": {**tc.model_dump(), "checklist": tc.checklist()}}


def _save_file(row: TestCaseRow) -> None:
    """Dashboard edits of file-backed cases are written back to the YAML file."""
    if row.source == "file" and row.path:
        p = Path(row.path)
        if p.parent.exists():
            p.write_text(row.yaml, encoding="utf-8")


@router.post("/test-cases", status_code=201)
def create_case(
    body: YamlIn, db: Session = Depends(get_db), owner: str = Depends(current_user_id)
) -> dict[str, Any]:
    try:
        tc = parse_test_case(body.yaml)
    except TestCaseError as e:
        raise HTTPException(422, str(e)) from e
    if db.scalar(select(TestCaseRow).where(TestCaseRow.owner_id == owner, TestCaseRow.case_id == tc.id)):
        raise HTTPException(409, f"a test case with id {tc.id} already exists")
    return repo.case_dict(repo.upsert_case(db, owner, body.yaml))


@router.get("/test-cases/{row_id}")
def get_case(
    row_id: str, db: Session = Depends(get_db), owner: str = Depends(current_user_id)
) -> dict[str, Any]:
    return repo.case_dict(_get(db, owner, row_id))


@router.put("/test-cases/{row_id}")
def update_case(
    row_id: str, body: YamlIn, db: Session = Depends(get_db), owner: str = Depends(current_user_id)
) -> dict[str, Any]:
    row = _get(db, owner, row_id)
    try:
        tc = parse_test_case(body.yaml)
    except TestCaseError as e:
        raise HTTPException(422, str(e)) from e
    clash = db.scalar(
        select(TestCaseRow).where(
            TestCaseRow.owner_id == owner, TestCaseRow.case_id == tc.id, TestCaseRow.id != row.id
        )
    )
    if clash:
        raise HTTPException(409, f"a test case with id {tc.id} already exists")
    row = repo.upsert_case(db, owner, body.yaml, source=row.source, row_id=row.id)
    _save_file(row)
    return repo.case_dict(row)


@router.delete("/test-cases/{row_id}", status_code=204)
def delete_case(row_id: str, db: Session = Depends(get_db), owner: str = Depends(current_user_id)) -> None:
    db.delete(_get(db, owner, row_id))


@router.post("/test-cases/sync")
def sync(db: Session = Depends(get_db), owner: str = Depends(current_user_id)) -> dict[str, Any]:
    return repo.sync_cases_from_folder(db, owner, get_settings().test_cases_dir)


class SuiteIn(BaseModel):
    name: str
    description: str = ""
    case_ids: list[str] = Field(default_factory=list)
    tags: list[str] = Field(default_factory=list)
    platform: str | None = None


def _suite_dict(r: SuiteRow) -> dict[str, Any]:
    return {
        "id": r.id,
        "name": r.name,
        "description": r.description,
        "case_ids": r.case_ids,
        "tags": r.tags,
        "platform": r.platform,
    }


@router.get("/suites")
def list_suites(db: Session = Depends(get_db), owner: str = Depends(current_user_id)) -> list[dict[str, Any]]:
    from qa_agent.agent.scripted import Suite, suite_cases

    cases = repo.all_cases(db, owner)
    out = []
    for r in db.scalars(select(SuiteRow).where(SuiteRow.owner_id == owner).order_by(SuiteRow.name)):
        d = _suite_dict(r)
        suite = Suite(name=r.name, case_ids=r.case_ids, tags=r.tags, platform=r.platform)  # type: ignore[arg-type]
        d["resolved_case_ids"] = [c.id for c in suite_cases(suite, cases)]
        out.append(d)
    return out


@router.post("/suites", status_code=201)
def create_suite(
    body: SuiteIn, db: Session = Depends(get_db), owner: str = Depends(current_user_id)
) -> dict[str, Any]:
    row = db.scalar(select(SuiteRow).where(SuiteRow.owner_id == owner, SuiteRow.name == body.name))
    if row is None:
        row = SuiteRow(owner_id=owner, name=body.name)
        db.add(row)
    row.description, row.case_ids, row.tags, row.platform = (
        body.description,
        body.case_ids,
        [t.lower() for t in body.tags],
        body.platform,
    )
    db.flush()
    return _suite_dict(row)


@router.delete("/suites/{suite_id}", status_code=204)
def delete_suite(suite_id: str, db: Session = Depends(get_db), owner: str = Depends(current_user_id)) -> None:
    row = db.get(SuiteRow, suite_id)
    if row is None or row.owner_id != owner:
        raise HTTPException(404, "suite not found")
    db.delete(row)
