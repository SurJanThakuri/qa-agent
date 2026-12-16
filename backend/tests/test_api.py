"""API integration tests: real FastAPI app + background runner + DB + demo shop, heuristic LLM."""

from __future__ import annotations

import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

REPO = Path(__file__).resolve().parents[2]
pytestmark = pytest.mark.browser


@pytest.fixture(scope="module")
def client(tmp_path_factory: pytest.TempPathFactory, demo_url: str) -> Iterator[TestClient]:
    mp = pytest.MonkeyPatch()
    data = tmp_path_factory.mktemp("data")
    mp.setenv("QA_AGENT_DATA_DIR", str(data))
    mp.setenv("QA_AGENT_RUNS_DIR", str(data / "runs"))
    mp.setenv("QA_AGENT_TEST_CASES_DIR", str(REPO / "test_cases"))
    mp.setenv("QA_AGENT_FRONTEND_DIST", str(data / "no-frontend"))
    mp.setenv("QA_AGENT_LLM", "heuristic")
    mp.setenv("QA_DEMO_USER", "test@shop.dev")
    mp.setenv("QA_DEMO_PASSWORD", "password123")
    from qa_agent.config import get_settings
    from qa_agent.db.session import get_engine

    get_settings.cache_clear()
    get_engine.cache_clear()
    from qa_agent.api.app import create_app

    with TestClient(create_app()) as c:
        c.demo_url = demo_url  # type: ignore[attr-defined]
        yield c
    get_settings.cache_clear()
    get_engine.cache_clear()
    mp.undo()


def app_body(url: str, name: str = "Buggy Shop") -> dict[str, Any]:
    return {
        "name": name,
        "platforms": ["web"],
        "web": {
            "base_url": url,
            "start_path": "/login.html",
            "stability_timeout_ms": 2000,
            "stability_quiet_ms": 250,
        },
        "test_accounts": [
            {"name": "shopper", "username_env": "QA_DEMO_USER", "password_env": "QA_DEMO_PASSWORD"}
        ],
        "destructive": {"mode": "ask", "keywords": ["delete", "deactivate"]},
        "budgets": {"max_steps": 12, "max_minutes": 5, "max_cost_usd": 1},
    }


def wait_done(c: TestClient, run_id: str, timeout: float = 240) -> dict[str, Any]:
    t0 = time.time()
    while time.time() - t0 < timeout:
        r = c.get(f"/api/runs/{run_id}").json()
        if r["status"] in ("completed", "failed", "cancelled", "error") and not r["active"]:
            return r  # type: ignore[no-any-return]
        time.sleep(0.5)
    raise AssertionError(f"run {run_id} did not finish: {r}")


def test_apps_crud_and_validation(client: TestClient) -> None:
    url = client.demo_url  # type: ignore[attr-defined]
    r = client.post("/api/apps", json=app_body(url, "Tmp App"))
    assert r.status_code == 201, r.text
    app = r.json()
    assert client.post("/api/apps", json=app_body(url, "Tmp App")).status_code == 409
    bad = client.post("/api/apps", json={"name": "x", "platforms": ["web"]})
    assert bad.status_code == 422 and "web" in bad.text
    bad2 = client.post("/api/apps", json={"name": "x", "platforms": ["windows"]})
    assert bad2.status_code == 422
    body = app_body(url, "Tmp App 2")
    body["platforms"] = ["web", "ios"]
    upd = client.put(f"/api/apps/{app['id']}", json=body)
    assert upd.status_code == 200 and upd.json()["platforms"] == ["web", "ios"]
    ios = client.post("/api/runs", json={"app_id": app["id"], "platform": "ios"})
    assert ios.status_code == 422 and "coming soon" in ios.text
    assert any(a["name"] == "Tmp App 2" for a in client.get("/api/apps").json())
    assert client.delete(f"/api/apps/{app['id']}").status_code == 204
    assert client.get(f"/api/apps/{app['id']}").status_code == 404


def test_dashboard_login_reaches_the_run(client: TestClient) -> None:
    """A login entered in the dashboard is exposed to the agent as placeholders, never as values."""
    url = client.demo_url  # type: ignore[attr-defined]
    app = client.post("/api/apps", json=app_body(url, "Login App")).json()
    cred = client.post(
        f"/api/apps/{app['id']}/credentials",
        json={
            "name": "shopper",
            "mode": "signup",
            "identifier_kind": "email",
            "identifier": "qa+{run}@shop.dev",
            "secret_kind": "password",
            "secret": "S3cret-Pass-1",
        },
    )
    assert cred.status_code == 201, cred.text
    run = client.post(
        "/api/runs",
        json={
            "app_id": app["id"],
            "mode": "explore",
            "charter": "Sign in with the test account",
            "budgets": {"max_steps": 5},
            "llm": "heuristic",
        },
    ).json()
    done = wait_done(client, run["id"])
    assert done["status"] == "completed", done
    accounts = done["environment"]["accounts"]
    assert any(a["name"] == "shopper" and a["mode"] == "signup" for a in accounts), accounts
    blob = client.get(f"/api/runs/{run['id']}/steps").text + client.get(f"/api/runs/{run['id']}").text
    assert "S3cret-Pass-1" not in blob
    assert "qa+{" not in blob  # the pattern itself is expanded, never persisted
    assert client.delete(f"/api/apps/{app['id']}").status_code == 204


def test_explore_run_live_findings_triage_reports(client: TestClient) -> None:
    url = client.demo_url  # type: ignore[attr-defined]
    app = client.post("/api/apps", json=app_body(url)).json()
    run = client.post(
        "/api/runs",
        json={
            "app_id": app["id"],
            "platform": "web",
            "mode": "explore",
            "charter": "Explore the shop",
            "budgets": {"max_steps": 14},
            "llm": "heuristic",
        },
    )
    assert run.status_code == 201, run.text
    rid = run.json()["id"]
    # live stream: snapshot first, then events
    with client.websocket_connect(f"/api/ws/runs/{rid}") as ws:
        snap = ws.receive_json()
        assert snap["type"] == "snapshot" and snap["run"]["id"] == rid
        kinds = set()
        for _ in range(40):
            ev = ws.receive_json()
            kinds.add(ev["type"])
            if "step" in kinds and "finding" in kinds:
                break
        assert {"step", "finding"} <= kinds
    done = wait_done(client, rid)
    assert done["status"] == "completed", done
    assert done["stats"]["steps"] == 14 and done["environment"]["browser"].startswith("chromium")
    steps = client.get(f"/api/runs/{rid}/steps").json()
    assert len(steps) >= 14 and steps[0]["screenshot"]
    shot = client.get(f"/api/runs/{rid}/artifacts/{steps[0]['screenshot']}")
    assert shot.status_code == 200 and shot.content[:4] == b"\x89PNG"
    assert client.get(f"/api/runs/{rid}/artifacts/..%2F..%2Fqa_agent.db").status_code == 404
    tree = client.get(f"/api/runs/{rid}/steps/{steps[0]['index']}/tree").json()
    assert tree["tree"] and tree["url"]
    assert done["artifacts"].get("video") and done["artifacts"].get("har")
    findings = client.get(f"/api/findings?run_id={rid}").json()
    assert findings and all(f["repro_steps"] for f in findings)
    assert client.get("/api/findings?severity=major%2B").status_code == 200
    graph = client.get(f"/api/runs/{rid}/app-map").json()
    assert len(graph["nodes"]) >= 3

    # triage: dismiss one finding -> fed into the next run as a known non-issue
    target = next(f for f in findings if "contrast" in f["title"].lower())
    r = client.patch(
        f"/api/findings/{target['id']}", json={"status": "dismissed", "note": "known design choice"}
    )
    assert r.json()["status"] == "dismissed"
    conf = next(f for f in findings if f["id"] != target["id"])
    assert (
        client.patch(f"/api/findings/{conf['id']}", json={"status": "confirmed"}).json()["status"]
        == "confirmed"
    )
    assert client.patch(f"/api/findings/{conf['id']}", json={"status": "bogus"}).status_code == 422
    known = client.get(f"/api/apps/{app['id']}/known-issues").json()
    assert known[0]["title"] == target["title"]
    md = client.get(f"/api/findings/{conf['id']}/markdown").json()["markdown"]
    assert md.startswith("## ") and "Steps to reproduce" in md
    exp = client.post(f"/api/findings/{conf['id']}/export/jira").json()
    assert exp["ok"] is False and "stub" in exp["message"] and exp["payload"]["fields"]["summary"]
    assert client.post(f"/api/findings/{conf['id']}/export/github").status_code in (200, 400)

    run2 = client.post(
        "/api/runs",
        json={"app_id": app["id"], "mode": "explore", "budgets": {"max_steps": 10}, "llm": "heuristic"},
    ).json()
    done2 = wait_done(client, run2["id"])
    titles2 = [f["title"] for f in client.get(f"/api/findings?run_id={run2['id']}").json()]
    assert target["title"] not in titles2
    assert done2["stats"]["suppressed_known"] >= 1, (target["title"], titles2, done2["stats"])

    # reports: all four types in all three formats
    for rtype in ("bug", "execution", "a11y", "release"):
        for fmt in ("html", "md", "pdf"):
            rep = client.post(f"/api/runs/{rid}/reports", json={"type": rtype, "format": fmt})
            assert rep.status_code == 201, rep.text
            dl = client.get(f"/api/reports/{rep.json()['id']}/download")
            assert dl.status_code == 200
            if fmt == "pdf":
                assert dl.content[:5] == b"%PDF-"
            elif fmt == "html":
                assert (
                    b"<!doctype html>" in dl.content[:50]
                    and b"data:image/png;base64" in dl.content
                    or rtype != "bug"
                )
                assert client.get(f"/api/reports/{rep.json()['id']}/view").status_code == 200
            else:
                assert dl.content.startswith(b"# ")
    reports = client.get(f"/api/reports?run_id={rid}").json()
    assert len(reports) == 12
    overview = client.get("/api/overview").json()
    assert overview["totals"]["runs"] >= 2 and overview["recent_runs"]


def test_scripted_and_hybrid_runs(client: TestClient) -> None:
    url = client.demo_url  # type: ignore[attr-defined]
    apps = client.get("/api/apps").json()
    app = (
        next((a for a in apps if a["name"] == "Buggy Shop"), None)
        or client.post("/api/apps", json=app_body(url)).json()
    )
    cases = client.get("/api/test-cases").json()
    assert {"TC-001", "TC-012"} <= {c["case_id"] for c in cases}  # synced from test_cases/
    run = client.post(
        "/api/runs",
        json={
            "app_id": app["id"],
            "mode": "scripted",
            "test_case_ids": ["TC-001"],
            "llm": "heuristic",
            "budgets": {"max_steps": 30},
        },
    ).json()
    done = wait_done(client, run["id"])
    assert done["case_results"][0]["status"] == "passed", done["case_results"]
    assert all(i["screenshot"] for i in done["case_results"][0]["items"])
    hybrid = client.post(
        "/api/runs",
        json={
            "app_id": app["id"],
            "mode": "hybrid",
            "test_case_ids": ["TC-001"],
            "hybrid_explore_steps": 4,
            "llm": "heuristic",
            "budgets": {"max_steps": 30},
        },
    ).json()
    done_h = wait_done(client, hybrid["id"])
    steps = client.get(f"/api/runs/{hybrid['id']}/steps").json()
    assert done_h["case_results"][0]["explore_steps"] == 4
    assert any(s["phase"] == "hybrid" for s in steps)
    bad = client.post("/api/runs", json={"app_id": app["id"], "mode": "scripted", "llm": "heuristic"})
    assert bad.status_code == 422
    rep = client.post(f"/api/runs/{run['id']}/reports", json={"type": "execution", "format": "html"})
    html = client.get(f"/api/reports/{rep.json()['id']}/view").text
    assert "TC-001" in html and "passed" in html


def test_pause_resume_cancel(client: TestClient) -> None:
    url = client.demo_url  # type: ignore[attr-defined]
    app = client.post("/api/apps", json=app_body(url, "Long")).json()
    run = client.post(
        "/api/runs",
        json={"app_id": app["id"], "mode": "explore", "budgets": {"max_steps": 200}, "llm": "heuristic"},
    ).json()
    rid = run["id"]
    for _ in range(100):
        if client.get(f"/api/runs/{rid}").json()["status"] == "running":
            break
        time.sleep(0.2)
    assert client.post(f"/api/runs/{rid}/pause").json()["status"] == "paused"
    time.sleep(1.5)
    n = len(client.get(f"/api/runs/{rid}/steps").json())
    time.sleep(1.5)
    assert len(client.get(f"/api/runs/{rid}/steps").json()) <= n + 1  # at most the in-flight step
    assert client.post(f"/api/runs/{rid}/resume").json()["status"] == "running"
    assert client.post(f"/api/runs/{rid}/cancel").status_code == 200
    done = wait_done(client, rid)
    assert done["status"] == "cancelled"
    assert client.post(f"/api/runs/{rid}/pause").status_code == 409
    assert client.post(f"/api/runs/{rid}/approvals/nope", json={"approved": True}).status_code == 404


def test_test_cases_settings_doctor(client: TestClient) -> None:
    v = client.post("/api/test-cases/validate", json={"yaml": "id: X\ntitle: T\nsteps: []"}).json()
    assert not v["valid"] and "steps" in v["errors"][0]["message"]
    ok = client.post(
        "/api/test-cases/validate", json={"yaml": "id: TC-900\ntitle: T\nsteps: [Open /]\nexpect: [Works]"}
    ).json()
    assert ok["valid"] and len(ok["parsed"]["checklist"]) == 2
    created = client.post(
        "/api/test-cases", json={"yaml": "id: TC-900\ntitle: T\ntags: [Smoke]\nsteps: [Open /]"}
    )
    assert created.status_code == 201 and created.json()["tags"] == ["smoke"]
    cid = created.json()["id"]
    assert (
        client.post("/api/test-cases", json={"yaml": "id: TC-900\ntitle: T\nsteps: [x]"}).status_code == 409
    )
    assert (
        client.put(f"/api/test-cases/{cid}", json={"yaml": "id: TC-900\ntitle: Renamed\nsteps: [x]"}).json()[
            "title"
        ]
        == "Renamed"
    )
    assert client.put(f"/api/test-cases/{cid}", json={"yaml": "nope: ["}).status_code == 422
    assert client.delete(f"/api/test-cases/{cid}").status_code == 204
    suites = client.get("/api/suites").json()
    assert any(s["name"] == "smoke" and "TC-001" in s["resolved_case_ids"] for s in suites)
    s = client.get("/api/settings").json()
    assert "api_key_present" in s and not any("sk-" in str(v) for v in s.values())
    s2 = client.put("/api/settings", json={"default_max_steps": 77, "theme": "dark", "bogus": 1}).json()
    assert s2["default_max_steps"] == 77 and s2["theme"] == "dark"
    assert client.put("/api/settings", json={"effort": "ultra"}).status_code == 422
    checks = client.get("/api/doctor").json()
    assert {c["name"] for c in checks} >= {"Python", "Database", "Anthropic API key"}
