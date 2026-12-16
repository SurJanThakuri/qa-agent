from __future__ import annotations

import importlib.util
import os
import socket
import sys
import threading
import time
from collections.abc import Iterator
from pathlib import Path

import httpx
import pytest
import uvicorn

REPO = Path(__file__).resolve().parents[2]
DEMO = REPO / "demo-apps" / "buggy-shop-web" / "server.py"

# Tests must not depend on the developer's .env: a local QA_AGENT_API_TOKEN would make every
# TestClient request 401. Empty values win over .env because load_dotenv(override=False) is used.
for _key in ("QA_AGENT_API_TOKEN", "QA_AGENT_CORS_ORIGINS", "ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN"):
    os.environ[_key] = ""


def _load_demo_module():  # type: ignore[no-untyped-def]
    spec = importlib.util.spec_from_file_location("buggy_shop_server", DEMO)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules["buggy_shop_server"] = mod
    spec.loader.exec_module(mod)
    return mod


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


class _Server(uvicorn.Server):
    def install_signal_handlers(self) -> None:  # pragma: no cover - thread server
        pass


@pytest.fixture(scope="session")
def demo_url() -> Iterator[str]:
    mod = _load_demo_module()
    port = free_port()
    config = uvicorn.Config(
        mod.create_app(slow_seconds=6.0), host="127.0.0.1", port=port, log_level="warning"
    )
    server = _Server(config)
    t = threading.Thread(target=server.run, daemon=True)
    t.start()
    url = f"http://127.0.0.1:{port}"
    for _ in range(100):
        try:
            if httpx.get(url + "/api/health").status_code == 200:
                break
        except httpx.HTTPError:
            time.sleep(0.05)
    yield url
    server.should_exit = True
    t.join(timeout=5)
