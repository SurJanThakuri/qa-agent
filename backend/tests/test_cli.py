"""CLI tests: app management, runs with CI exit codes, reports, findings, case validation."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
import yaml
from typer.testing import CliRunner

REPO = Path(__file__).resolve().parents[2]
pytestmark = pytest.mark.browser


@pytest.fixture(scope="module")
def env(tmp_path_factory: pytest.TempPathFactory, demo_url: str) -> Iterator[dict[str, str]]:
    mp = pytest.MonkeyPatch()
    data = tmp_path_factory.mktemp("cli")
    mp.setenv("QA_AGENT_DATA_DIR", str(data))
    mp.setenv("QA_AGENT_RUNS_DIR", str(data / "runs"))
    mp.setenv("QA_AGENT_TEST_CASES_DIR", str(REPO / "test_cases"))
    mp.setenv("QA_AGENT_LLM", "heuristic")
    mp.setenv("QA_DEMO_USER", "test@shop.dev")
    mp.setenv("QA_DEMO_PASSWORD", "password123")
    from qa_agent.config import get_settings
    from qa_agent.db.session import get_engine

    get_settings.cache_clear()
    get_engine.cache_clear()
    cfg = data / "shop.yaml"
    cfg.write_text(
        yaml.safe_dump(
            {
                "name": "cli-shop",
                "platforms": ["web"],
                "web": {
                    "base_url": demo_url,
                    "start_path": "/login.html",
                    "stability_timeout_ms": 2000,
                    "stability_quiet_ms": 250,
                },
                "test_accounts": [
                    {"name": "shopper", "username_env": "QA_DEMO_USER", "password_env": "QA_DEMO_PASSWORD"}
                ],
                "destructive": {"mode": "ask", "keywords": ["delete", "deactivate"]},
            }
        ),
        encoding="utf-8",
    )
    yield {"config": str(cfg), "data": str(data), "url": demo_url}
    get_settings.cache_clear()
    get_engine.cache_clear()
    mp.undo()


def qa(*args: str) -> tuple[int, str]:
    from qa_agent.cli import app

    res = CliRunner().invoke(app, list(args))
    if res.exception and not isinstance(res.exception, SystemExit):
        raise res.exception
    return res.exit_code, res.output


def test_apps_and_validation(env: dict[str, str]) -> None:
    code, out = qa("apps", "add", "--file", env["config"])
    assert code == 0 and "cli-shop" in out
    code, out = qa("apps", "add", "--name", "flags-app", "--url", env["url"])
    assert code == 0
    code, out = qa("apps", "list")
    assert "cli-shop" in out and "flags-app" in out
    code, out = qa("apps", "show", "cli-shop")
    assert "login.html" in out
    assert qa("apps", "show", "nope")[0] == 3
    code, out = qa("cases", "validate", str(REPO / "test_cases/demo/login.yaml"))
    assert code == 0 and "TC-001" in out
    bad = Path(env["data"]) / "bad.yaml"
    bad.write_text("id: X\ntitle: T\nsteps: []\n", encoding="utf-8")
    assert qa("cases", "validate", str(bad))[0] == 1


def test_run_exit_codes_reports_findings(env: dict[str, str]) -> None:
    code, out = qa(
        "run",
        "--app",
        env["config"],
        "--mode",
        "explore",
        "--max-steps",
        "8",
        "--headless",
        "--fail-on",
        "none",
        "--report",
        "bug:md",
    )
    assert code == 0, out
    assert "Status: completed" in out and "Report:" in out
    run_id = out.split("run ", 1)[1].split()[0]
    code, _ = qa("run", "--app", "cli-shop", "--max-steps", "8", "--headless", "--fail-on", "trivial")
    assert code == 1  # findings at/above threshold
    code, out = qa(
        "report",
        run_id,
        "--type",
        "release",
        "--format",
        "pdf",
        "--out",
        str(Path(env["data"]) / "release.pdf"),
    )
    assert code == 0 and (Path(env["data"]) / "release.pdf").read_bytes()[:5] == b"%PDF-"
    assert qa("report", run_id, "--type", "nope")[0] == 3
    code, out = qa("findings", "list", "--app", "cli-shop", "--severity", "minor+")
    assert code == 0 and "minor" in out
    # scripted: passing case -> 0, failing case (planted BUG-08) -> 1
    code, out = qa(
        "run",
        "--app",
        "cli-shop",
        "--mode",
        "scripted",
        "--cases",
        "test_cases/demo/login.yaml",
        "--headless",
        "--fail-on",
        "none",
    )
    assert code == 0 and "TC-001 PASSED" in out, out
    code, out = qa(
        "run",
        "--app",
        "cli-shop",
        "--mode",
        "scripted",
        "--cases",
        "test_cases/demo/cart_quantity.yaml",
        "--headless",
        "--fail-on",
        "none",
    )
    assert code == 1 and "TC-020 FAILED" in out, out
    # usage errors -> 3, run errors -> 2
    assert qa("run", "--app", "missing-app")[0] == 3
    assert qa("run", "--app", "cli-shop", "--platform", "ios")[0] == 3
    assert qa("run", "--app", "cli-shop", "--mode", "scripted")[0] == 3
    assert qa("run", "--app", "cli-shop", "--mode", "scripted", "--cases", "nope/*.yaml")[0] == 3
    code, out = qa("run", "--app", "cli-shop", "--platform", "android", "--headless")
    assert code == 2 and "not configured for android" in out
