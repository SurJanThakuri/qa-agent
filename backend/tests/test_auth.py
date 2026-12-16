"""Optional API token guard: off by default, required for non-local traffic, skipped on loopback."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

REPO = Path(__file__).resolve().parents[2]
TOKEN = "test-secret-token"
LOOPBACK = "http://127.0.0.1:8000"


@pytest.fixture()
def make_client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Callable[..., TestClient]]:
    """Build API clients with a chosen token and Host header (loopback = the local desktop app)."""
    started: list[TestClient] = []

    def _make(token: str = TOKEN, base_url: str | None = None) -> TestClient:
        monkeypatch.setenv("QA_AGENT_DATA_DIR", str(tmp_path))
        monkeypatch.setenv("QA_AGENT_RUNS_DIR", str(tmp_path / "runs"))
        monkeypatch.setenv("QA_AGENT_TEST_CASES_DIR", str(REPO / "test_cases"))
        monkeypatch.setenv("QA_AGENT_FRONTEND_DIST", str(tmp_path / "no-frontend"))
        monkeypatch.setenv("QA_AGENT_LLM", "heuristic")
        monkeypatch.setenv("QA_AGENT_API_TOKEN", token)
        from qa_agent.config import get_settings
        from qa_agent.db.session import get_engine

        get_settings.cache_clear()
        get_engine.cache_clear()
        from qa_agent.api.app import create_app

        c = TestClient(create_app(), base_url=base_url) if base_url else TestClient(create_app())
        c.__enter__()
        started.append(c)
        return c

    yield _make

    for c in started:
        c.__exit__(None, None, None)
    from qa_agent.config import get_settings
    from qa_agent.db.session import get_engine

    get_settings.cache_clear()
    get_engine.cache_clear()


# ------------------------------------------------------------------ health


def test_health_is_open(make_client: Callable[..., TestClient]) -> None:
    assert make_client().get("/api/health").status_code == 200


def test_health_reports_auth_required_only_for_remote(make_client: Callable[..., TestClient]) -> None:
    assert make_client().get("/api/health").json()["auth_required"] is True
    assert make_client(base_url=LOOPBACK).get("/api/health").json()["auth_required"] is False


def test_health_without_token_set(make_client: Callable[..., TestClient]) -> None:
    h = make_client(token="").get("/api/health").json()
    assert h["status"] == "ok"
    assert h["auth_required"] is False


# ------------------------------------------------------------------ token guard


def test_api_requires_token(make_client: Callable[..., TestClient]) -> None:
    c = make_client()
    assert c.get("/api/settings").status_code == 401
    assert c.get("/api/settings", headers={"Authorization": "Bearer wrong"}).status_code == 401


def test_api_accepts_header_or_bearer(make_client: Callable[..., TestClient]) -> None:
    c = make_client()
    assert c.get("/api/settings", headers={"X-QA-Agent-Token": TOKEN}).status_code == 200
    assert c.get("/api/settings", headers={"Authorization": f"Bearer {TOKEN}"}).status_code == 200


def test_loopback_needs_no_token(make_client: Callable[..., TestClient]) -> None:
    """The local desktop app talks to 127.0.0.1; no token prompt should ever appear there."""
    c = make_client(base_url=LOOPBACK)
    assert c.get("/api/settings").status_code == 200
    assert c.get("/api/overview").status_code == 200


def test_proxied_loopback_still_needs_token(make_client: Callable[..., TestClient]) -> None:
    """A tunnel (cloudflared/ngrok) also lands on loopback but forwards headers -> not trusted."""
    c = make_client(base_url=LOOPBACK)
    proxied = {"X-Forwarded-For": "203.0.113.7"}
    assert c.get("/api/settings", headers=proxied).status_code == 401
    ok = c.get("/api/settings", headers={**proxied, "X-QA-Agent-Token": TOKEN})
    assert ok.status_code == 200


def test_websocket_requires_token(make_client: Callable[..., TestClient]) -> None:
    c = make_client()
    with (
        pytest.raises(WebSocketDisconnect),
        c.websocket_connect("/api/ws/runs/does-not-exist") as ws,
    ):
        ws.receive_json()
    # With a valid token the handshake succeeds (the run itself does not exist).
    with c.websocket_connect(f"/api/ws/runs/does-not-exist?token={TOKEN}") as ws:
        msg = ws.receive_json()
        assert msg["type"] == "error"


def test_loopback_host_detection() -> None:
    """WebSocket tests can't set Host (starlette hardcodes ws://testserver), so cover the helper."""
    from qa_agent.api.deps import is_trusted_local

    assert is_trusted_local({"host": "127.0.0.1:8000"})
    assert is_trusted_local({"host": "LOCALHOST:8000"})
    assert is_trusted_local({"host": "[::1]:8000"})
    assert not is_trusted_local({"host": "qa-agent.example.com"})
    assert not is_trusted_local({"host": "192.168.1.20:8000"})
    assert not is_trusted_local({"host": "127.0.0.1:8000", "x-forwarded-for": "203.0.113.7"})
    assert not is_trusted_local({})


# ------------------------------------------------------------------ AI key from the UI


def test_api_key_is_saved_from_dashboard_and_never_echoed(
    make_client: Callable[..., TestClient], tmp_path: Path
) -> None:
    c = make_client(token="", base_url=LOOPBACK)
    key = "sk-ant-api03-dashboard-secret-4f2a"
    r = c.put("/api/settings", json={"anthropic_api_key": key})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["api_key_present"] is True
    assert body["api_key_source"] == "settings"
    assert body["api_key_hint"] == "…4f2a"
    assert key not in r.text
    assert key not in c.get("/api/settings").text
    assert key not in c.get("/api/health").text
    # persisted locally, so it survives a restart
    assert key in (tmp_path / "settings.json").read_text(encoding="utf-8")

    cleared = c.put("/api/settings", json={"anthropic_api_key": ""}).json()
    assert cleared["api_key_present"] is False
    assert cleared["api_key_source"] == "none"


def test_api_key_enables_anthropic_mode(make_client: Callable[..., TestClient]) -> None:
    c = make_client(token="", base_url=LOOPBACK)
    c.put("/api/settings", json={"anthropic_api_key": "sk-ant-test-key-9876", "llm": "auto"})
    assert c.get("/api/settings").json()["effective_llm"] == "anthropic"
