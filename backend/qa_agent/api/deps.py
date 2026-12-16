"""FastAPI dependencies. ``current_user_id`` is the single seam where auth plugs in later."""

from __future__ import annotations

import hmac
from collections.abc import Iterator, Mapping

from fastapi import Depends, HTTPException, Request, WebSocket
from sqlalchemy.orm import Session

from qa_agent.config import get_settings
from qa_agent.db.session import ensure_local_user, session_factory
from qa_agent.runner.manager import RunManager

API_TOKEN_HEADER = "x-qa-agent-token"
_LOOPBACK_NAMES = {"127.0.0.1", "localhost", "::1"}


def _host_is_loopback(host_header: str | None) -> bool:
    """True for Host headers that address this machine directly (127.0.0.1:8000, [::1]:8000, localhost)."""
    if not host_header:
        return False
    h = host_header.strip().lower()
    if h.startswith("["):  # [::1]:8000
        name = h[1 : h.find("]")] if "]" in h else h[1:]
    elif h.count(":") == 1:  # 127.0.0.1:8000
        name = h.split(":", 1)[0]
    else:
        name = h  # plain host, or bare IPv6 without brackets
    return name in _LOOPBACK_NAMES


def is_trusted_local(headers: Mapping[str, str]) -> bool:
    """Local desktop traffic (no token needed): direct loopback host and not forwarded by a proxy.

    Cloudflare/ngrok-style tunnels rewrite Host to the public domain and add X-Forwarded-For, so they
    still require the token even though the tunnel client runs on this machine.
    """
    lowered = {k.lower(): v for k, v in headers.items()}
    if any(lowered.get(h) for h in ("x-forwarded-for", "x-forwarded-host", "x-real-ip", "forwarded")):
        return False
    return _host_is_loopback(lowered.get("host"))


def _token_valid(provided: str | None) -> bool:
    expected = get_settings().api_token.strip()
    if not expected:
        return True  # auth disabled
    if not provided:
        return False
    return hmac.compare_digest(provided, expected)


def _extract_bearer(auth: str | None) -> str | None:
    if not auth:
        return None
    if auth.lower().startswith("bearer "):
        return auth[7:].strip()
    return None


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


def require_api_access(request: Request) -> None:
    """Optional token guard (no-op when QA_AGENT_API_TOKEN is unset)."""
    settings = get_settings()
    if not settings.api_token.strip():
        return
    if request.url.path == "/api/health":
        return
    if settings.token_local_bypass and is_trusted_local(request.headers):
        return
    provided = request.headers.get(API_TOKEN_HEADER) or _extract_bearer(request.headers.get("authorization"))
    if not _token_valid(provided):
        raise HTTPException(401, "Missing or invalid API token")


async def require_ws_access(ws: WebSocket) -> None:
    """Optional token guard for WebSocket connections."""
    settings = get_settings()
    if not settings.api_token.strip():
        return
    if settings.token_local_bypass and is_trusted_local(ws.headers):
        return
    provided = (
        ws.headers.get(API_TOKEN_HEADER)
        or _extract_bearer(ws.headers.get("authorization"))
        or ws.query_params.get("token")
    )
    if not _token_valid(provided):
        await ws.close(code=4401)
        raise HTTPException(401, "Missing or invalid API token")
