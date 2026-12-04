"""FastAPI dependencies. ``current_user_id`` is the single seam where auth plugs in later."""

from __future__ import annotations

from collections.abc import Iterator

from fastapi import Depends, HTTPException, Request
from sqlalchemy.orm import Session

from qa_agent.db.session import ensure_local_user, session_factory
from qa_agent.runner.manager import RunManager


def get_db() -> Iterator[Session]:
    s = session_factory()()
    try:
        yield s
        s.commit()
    except Exception:
        s.rollback()
        raise
    finally:
        s.close()


def current_user_id(db: Session = Depends(get_db)) -> str:
    # Local single-user mode. Replace with real authentication (e.g. a session cookie / OIDC) for teams.
    return ensure_local_user(db)


def get_manager(request: Request) -> RunManager:
    mgr = getattr(request.app.state, "manager", None)
    if mgr is None:
        raise HTTPException(503, "run manager not ready")
    return mgr  # type: ignore[no-any-return]
