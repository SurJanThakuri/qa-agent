"""Optional API token guard: off by default, enforced for /api (except health) and WebSocket when set."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

REPO = Path(__file__).resolve().parents[2]
TOKEN = "test-secret-token"


@pytest.fixture()
def secured_client(tmp_path: Path) -> Iterator[TestClient]:
    mp = pytest.MonkeyPatch()
    mp.setenv("QA_AGENT_DATA_DIR", str(tmp_path))
    mp.setenv("QA_AGENT_RUNS_DIR", str(tmp_path / "runs"))
    mp.setenv("QA_AGENT_TEST_CASES_DIR", str(REPO / "test_cases"))
    mp.setenv("QA_AGENT_FRONTEND_DIST", str(tmp_path / "no-frontend"))
    mp.setenv("QA_AGENT_LLM", "heuristic")
    mp.setenv("QA_AGENT_API_TOKEN", TOKEN)
    from qa_agent.config import get_settings
    from qa_agent.db.session import get_engine

    get_settings.cache_clear()
    get_engine.cache_clear()
    from qa_agent.api.app import create_app

    with TestClient(create_app()) as c:
        yield c
    get_settings.cache_clear()
    get_engine.cache_clear()
    mp.undo()


def test_health_is_open(secured_client: TestClient) -> None:
    assert secured_client.get("/api/health").status_code == 200


def test_api_requires_token(secured_client: TestClient) -> None:
    assert secured_client.get("/api/settings").status_code == 401
    assert secured_client.get("/api/settings", headers={"Authorization": "Bearer wrong"}).status_code == 401


def test_api_accepts_header_or_bearer(secured_client: TestClient) -> None:
    r = secured_client.get("/api/settings", headers={"X-QA-Agent-Token": TOKEN})
    assert r.status_code == 200
    r = secured_client.get("/api/settings", headers={"Authorization": f"Bearer {TOKEN}"})
    assert r.status_code == 200


def test_websocket_requires_token(secured_client: TestClient) -> None:
    with (
        pytest.raises(WebSocketDisconnect),
        secured_client.websocket_connect("/api/ws/runs/does-not-exist") as ws,
    ):
        ws.receive_json()
    # With a valid token the handshake succeeds (the run itself does not exist).
    with secured_client.websocket_connect(f"/api/ws/runs/does-not-exist?token={TOKEN}") as ws:
        msg = ws.receive_json()
        assert msg["type"] == "error"
