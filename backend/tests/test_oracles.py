"""Oracle unit tests on synthetic observations and the Android fixtures."""

from __future__ import annotations

import json
from pathlib import Path

from qa_agent.config import AndroidConfig, AppConfig, Settings, WebConfig
from qa_agent.drivers.android import parse_uiautomator_xml
from qa_agent.drivers.base import ActionResult, LogEntry, NetworkEntry, Observation, TapAction
from qa_agent.drivers.ui_tree import Bounds, UIElement
from qa_agent.oracles import android as ao
from qa_agent.oracles import common as co
from qa_agent.oracles import web as wo
from qa_agent.oracles.base import OracleContext, default_oracles, run_oracles

FIX = Path(__file__).parent / "fixtures" / "android"
APP_A = AppConfig(name="a", platforms=["android"], android=AndroidConfig(package="com.example.shop"))
APP_W = AppConfig(name="w", web=WebConfig(base_url="http://h"))


def ctx(obs: Observation, app: AppConfig = APP_W, new: bool = True, **kw: object) -> OracleContext:
    return OracleContext(
        obs=obs,
        prev_obs=kw.pop("prev", None),
        app=app,
        settings=Settings(),
        step_index=3,
        is_new_screen=new,
        **kw,
    )  # type: ignore[arg-type]


def logcat() -> list[LogEntry]:
    return [
        LogEntry(level="error", text=e["message"], source="logcat")
        for e in json.loads((FIX / "logcat_crash.json").read_text(encoding="utf-8"))
    ]


async def test_android_crash_anr_process_died() -> None:
    obs = Observation(
        platform="android",
        tree=parse_uiautomator_xml((FIX / "login.xml").read_text(encoding="utf-8")),
        logs=logcat(),
        activity=".Cart",
        perf={"app_state": 1},
    )
    c = ctx(obs, APP_A)
    crash = await ao.CrashOracle().check(c)
    assert crash and crash[0].severity == "critical" and "NumberFormatException" in crash[0].title
    assert "FATAL EXCEPTION" in (crash[0].evidence.log_excerpt or "")
    assert (await ao.ANROracle().check(c))[0].dedupe_key == "anr"
    assert (await ao.ProcessDiedOracle().check(c))[0].category == "crash"
    a11y = await ao.MissingContentDescriptionOracle().check(c)
    assert any("help" in f.title for f in a11y)


async def test_android_crash_dialog_and_slow_transition() -> None:
    obs = Observation(
        platform="android",
        tree=parse_uiautomator_xml((FIX / "crash_dialog.xml").read_text(encoding="utf-8")),
        activity=".X",
        perf={"transition_ms": 4000},
    )
    c = ctx(obs, APP_A, last_action=TapAction(element_id="e1"), last_result=ActionResult(navigated=True))
    assert (await ao.CrashOracle().check(c))[0].title.startswith("App crash dialog")
    assert (await ao.SlowTransitionOracle().check(c))[0].category == "performance"
    # default oracle set for android runs them all and never raises
    out = await run_oracles(default_oracles("android"), c)
    assert {f.oracle for f in out} >= {"android_crash", "android_slow_transition"}


def el(id: str, role: str, label: str = "", **kw: object) -> UIElement:
    return UIElement(id=id, role=role, label=label, bounds=Bounds(width=10, height=10), **kw)  # type: ignore[arg-type]


async def test_web_and_common_oracles() -> None:
    obs = Observation(
        platform="web",
        url="http://h/cart.html",
        tree=[
            el("e1", "text", "Total: -$19.00"),
            el("e2", "text", "Error 500: undefined"),
            el("e3", "progressbar", "", extra={"busy": True}),
        ],
        logs=[
            LogEntry(level="error", text="Uncaught TypeError: x is undefined", source="pageerror"),
            LogEntry(level="error", text="Failed to load resource: 404"),
        ],
        network=[
            NetworkEntry(
                url="http://h/api/coupon", method="POST", status=500, resource_type="fetch", duration_ms=50
            ),
            NetworkEntry(url="http://h/api/login", method="POST", status=401, resource_type="fetch"),
            NetworkEntry(url="http://h/img/x.png", status=404, resource_type="image"),
            NetworkEntry(url="http://h/api/slow", status=200, resource_type="fetch", duration_ms=8000),
        ],
        perf={"load_ms": 4200},
    )
    c = ctx(obs)
    con = await wo.ConsoleErrorOracle().check(c)
    assert len(con) == 1 and con[0].severity == "major" and con[0].category == "crash"
    net = await wo.NetworkErrorOracle().check(c)
    titles = [f.title for f in net]
    assert "Server error: POST /api/coupon → 500" in titles and "Broken image: /img/x.png (404)" in titles
    assert not any("login" in t for t in titles)  # expected 4xx on API calls are not bugs
    perf = await wo.PerformanceOracle().check(c)
    assert any("Slow page load" in f.title for f in perf) and any("/api/slow" in f.title for f in perf)
    content = await co.ContentErrorOracle().check(c)
    assert any("Negative amount" in f.title for f in content) and any("undefined" in f.title for f in content)
    c.settings.stuck_loading_seconds = 0
    assert (await co.StuckLoadingOracle().check(c))[0].category == "performance"
    dead = await co.DeadEndOracle().check(
        ctx(Observation(platform="web", url="http://h/x", tree=[el("e1", "heading", "Thanks")]))
    )
    assert dead and dead[0].category == "ux"
    assert wo.wcag_from_tags(["wcag2aa", "wcag143", "cat.color"]) == ["1.4.3"]


async def test_noop_oracle() -> None:
    btn = el("e5", "button", "Save for later", clickable=True)
    prev = Observation(platform="web", url="http://h/p", tree=[btn])
    now = Observation(platform="web", url="http://h/p", tree=[btn])
    c = ctx(
        now,
        prev=prev,
        last_action=TapAction(element_id="e5"),
        last_action_element=btn,
        last_result=ActionResult(ok=True),
    )
    assert (await co.NoOpActionOracle().check(c))[0].title == "Button 'Save for later' does nothing"
    now2 = Observation(platform="web", url="http://h/p", tree=[btn, el("e6", "text", "Saved!")])
    c2 = ctx(
        now2,
        prev=prev,
        last_action=TapAction(element_id="e5"),
        last_action_element=btn,
        last_result=ActionResult(ok=True),
    )
    assert await co.NoOpActionOracle().check(c2) == []
