"""Engine/session management and migrations."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from functools import lru_cache
from pathlib import Path

from sqlalchemy import Engine, create_engine, event, select
from sqlalchemy.orm import Session, sessionmaker

from qa_agent.config import get_settings

LOCAL_USERNAME = "local"
BACKEND_DIR = Path(__file__).resolve().parents[2]


@lru_cache
def get_engine(url: str | None = None) -> Engine:
    url = url or get_settings().db_url
    kwargs: dict[str, object] = {}
    if url.startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False, "timeout": 30}
    engine = create_engine(url, **kwargs)
    if url.startswith("sqlite"):

        @event.listens_for(engine, "connect")
        def _pragmas(dbapi_conn, _rec):  # type: ignore[no-untyped-def]
            cur = dbapi_conn.cursor()
            cur.execute("PRAGMA foreign_keys=ON")
            cur.execute("PRAGMA journal_mode=WAL")
            cur.close()

    return engine


def session_factory() -> sessionmaker[Session]:
    return sessionmaker(bind=get_engine(), expire_on_commit=False)


@contextmanager
def db_session() -> Iterator[Session]:
    s = session_factory()()
    try:
        yield s
        s.commit()
    except Exception:
        s.rollback()
        raise
    finally:
        s.close()


def migrate() -> None:
    """Upgrade the database to the latest Alembic revision."""
    from alembic import command
    from alembic.config import Config

    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "qa_agent" / "db" / "migrations"))
    cfg.set_main_option("sqlalchemy.url", get_settings().db_url)
    cfg.attributes["engine"] = get_engine()
    command.upgrade(cfg, "head")


def ensure_local_user(s: Session) -> str:
    from qa_agent.db.models import User

    user = s.scalar(select(User).where(User.username == LOCAL_USERNAME))
    if user is None:
        user = User(username=LOCAL_USERNAME, display_name="Local user")
        s.add(user)
        s.flush()
    return user.id


def init_db() -> None:
    migrate()
    with db_session() as s:
        ensure_local_user(s)
