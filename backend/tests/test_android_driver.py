"""Android driver tests on recorded UIAutomator fixtures with a fake Appium session (no emulator needed)."""

from __future__ import annotations

import base64
import json
from pathlib import Path
from typing import Any

import pytest

from qa_agent.config import AndroidConfig, AppConfig
from qa_agent.drivers.android import AndroidDriver, logcat_level, parse_bounds, parse_uiautomator_xml
from qa_agent.drivers.base import (
    BackAction,
    BackgroundAppAction,
    DriverUnavailableError,
    RotateAction,
    ScrollAction,
    SetNetworkAction,
    TapAction,
    TypeAction,
)
from qa_agent.drivers.ui_tree import iter_elements, render_compact, structure_fingerprint

FIX = Path(__file__).parent / "fixtures" / "android"
BULLETS = "•" * 4


def xml(name: str) -> str:
    return (FIX / name).read_text(encoding="utf-8")


def test_parse_bounds() -> None:
    b = parse_bounds("[44,300][1036,420]")
    assert (b.x, b.y, b.width, b.height) == (44, 300, 992, 120)
    assert parse_bounds("garbage").width == 0


def test_parse_login_screen() -> None:
    tree = parse_uiautomator_xml(xml("login.xml"))
    els = list(iter_elements(tree))
    by_rid = {e.extra["resource_id"]: e for e in els if e.extra.get("resource_id")}
    # layout containers collapsed; hidden button dropped
    assert not any(e.extra["class_name"].endswith("LinearLayout") for e in els)
    assert not any(e.name == "Hidden" for e in els)
    email = by_rid["email"]
    assert email.role == "textbox" and email.editable and email.label == "Email" and email.value == ""
    pw = by_rid["password"]
    assert pw.value == BULLETS and pw.focused and pw.extra["missing_label"]
    assert by_rid["remember"].role == "checkbox" and by_rid["remember"].extra["checked"] is True
    assert by_rid["sign_in"].role == "button" and by_rid["sign_in"].name == "SIGN IN"
    help_btn = by_rid["help"]
    assert help_btn.role == "button" and help_btn.extra["missing_label"]  # no content-desc
    assert by_rid["forgot"].role == "button"  # clickable TextView
    assert all(e.extra["xpath"].startswith("/hierarchy/android.widget.FrameLayout[1]") for e in els)
    assert by_rid["sign_in"].extra["xpath"].endswith("android.widget.Button[1]")
    ids = [e.id for e in els]
    assert len(ids) == len(set(ids))
    text = render_compact(tree)
    assert "hunter22" not in text and '"SIGN IN"' in text


def test_parse_list_and_fingerprint_is_data_independent() -> None:
    tree = parse_uiautomator_xml(xml("product_list.xml"))
    els = list(iter_elements(tree))
    lst = next(e for e in els if e.role == "list")
    assert lst.extra["scrollable"] and len(lst.children) == 2
    row = lst.children[0]
    assert row.clickable and any(c.label == "Classic Tee" for c in row.children)
    imgs = [e for e in els if e.role == "image"]
    assert imgs[0].label == "Classic Tee photo" and not imgs[1].label
    assert any(e.role == "progressbar" and e.extra["busy"] for e in els)
    other = xml("product_list.xml").replace("Classic Tee", "Other").replace("$19.00", "$5.00")
    assert structure_fingerprint(tree, ".ProductList") == structure_fingerprint(
        parse_uiautomator_xml(other), ".ProductList"
    )


def test_logcat_levels() -> None:
    assert logcat_level("SEVERE") == "error"
    assert logcat_level("F") == "fatal"
    assert logcat_level("WARNING") == "warning"
    assert logcat_level("INFO") == "info"


class FakeAppium:
    """Minimal stand-in for appium.webdriver.Remote recording every call."""

    def __init__(self) -> None:
        self.calls: list[tuple[Any, ...]] = []
        self.page_source = xml("login.xml")
        self.current_activity = ".LoginActivity"
        self.current_package = "com.example.shop"
        self.orientation = "PORTRAIT"
        self.capabilities = {
            "deviceName": "Pixel_7_API_34",
            "platformVersion": "14",
            "deviceScreenSize": "1080x2340",
        }
        self.logs = json.loads((FIX / "logcat_crash.json").read_text(encoding="utf-8"))
        self.sent: list[str] = []

    def execute_script(self, name: str, args: dict[str, Any]) -> None:
        self.calls.append(("script", name, args))

    def get_screenshot_as_png(self) -> bytes:
        return b"\x89PNG fake"

    def get_log(self, kind: str) -> list[dict[str, Any]]:
        out, self.logs = self.logs, []
        return out

    def get_window_size(self) -> dict[str, int]:
        return {"width": 1080, "height": 2340}

    def query_app_state(self, pkg: str) -> int:
        return 4

    def find_element(self, by: str, xp: str) -> Any:
        fake = self

        class El:
            def clear(self) -> None:
                fake.calls.append(("clear", xp))

            def send_keys(self, t: str) -> None:
                fake.sent.append(t)

        return El()

    def press_keycode(self, code: int) -> None:
        self.calls.append(("key", code))

    def swipe(self, *a: int) -> None:
        self.calls.append(("swipe", *a))

    def back(self) -> None:
        self.calls.append(("back",))

    def background_app(self, s: float) -> None:
        self.calls.append(("background", s))

    def set_network_connection(self, v: int) -> None:
        self.calls.append(("network", v))

    def set_network_speed(self, v: str) -> None:
        self.calls.append(("speed", v))

    def start_recording_screen(self) -> None:
        self.calls.append(("rec",))

    def stop_recording_screen(self) -> str:
        return base64.b64encode(b"mp4data").decode()

    def terminate_app(self, p: str) -> None:
        self.calls.append(("terminate", p))

    def activate_app(self, p: str) -> None:
        self.calls.append(("activate", p))

    def quit(self) -> None:
        self.calls.append(("quit",))


def _cfg() -> AppConfig:
    return AppConfig(
        name="shop-android",
        platforms=["android"],
        android=AndroidConfig(package="com.example.shop", activity=".LoginActivity", slow_transition_ms=0),
    )


async def test_android_driver_with_fake_appium(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APP_PW", "s3cret!")
    fake = FakeAppium()
    d = AndroidDriver(run_dir=tmp_path, appium_driver=fake, secret_names=["APP_PW"])
    await d.start(_cfg())
    obs = await d.observe()
    assert obs.platform == "android" and obs.activity == ".LoginActivity" and obs.screenshot
    assert any("FATAL EXCEPTION" in log.text for log in obs.logs)
    assert obs.viewport == {"width": 1080, "height": 2340}
    els = {e.extra.get("resource_id"): e for e in iter_elements(obs.tree)}
    assert (await d.act(TypeAction(element_id=els["password"].id, text="{{env:APP_PW}}", submit=True))).ok
    assert fake.sent == ["s3cret!"] and ("key", 66) in fake.calls
    assert (await d.act(TapAction(element_id=els["sign_in"].id))).ok
    cx, cy = els["sign_in"].bounds.center
    assert ("script", "mobile: clickGesture", {"x": int(cx), "y": int(cy)}) in fake.calls
    assert (await d.act(ScrollAction(direction="down"))).ok
    swipe = next(c for c in fake.calls if c[0] == "swipe")
    assert swipe[2] > swipe[4]  # finger moves up to scroll down
    assert (await d.act(BackAction())).ok and ("back",) in fake.calls
    assert (await d.act(RotateAction())).ok and fake.orientation == "LANDSCAPE"
    assert (await d.act(BackgroundAppAction(seconds=2))).ok and ("background", 2) in fake.calls
    assert (await d.act(SetNetworkAction(mode="offline"))).ok and ("network", 0) in fake.calls
    res = await d.act(TapAction(element_id="e999"))
    assert not res.ok and "Unknown element" in (res.error or "")
    await d.reset()
    assert ("activate", "com.example.shop") in fake.calls
    env = d.environment()
    assert env["device"] == "Pixel_7_API_34" and env["os_version"] == "14"
    await d.stop()
    art = await d.collect_artifacts(tmp_path)
    assert art.video and art.video.read_bytes() == b"mp4data"
    assert art.logcat and "FATAL EXCEPTION" in art.logcat.read_text(encoding="utf-8")


async def test_android_driver_fails_clearly_without_appium() -> None:
    cfg = _cfg()
    assert cfg.android
    cfg.android.appium_url = "http://127.0.0.1:1"
    with pytest.raises(DriverUnavailableError, match="Appium server is not reachable"):
        await AndroidDriver().start(cfg)


async def test_ios_stub() -> None:
    from qa_agent.drivers.ios import IOSDriver

    with pytest.raises(NotImplementedError, match="iOS support planned"):
        await IOSDriver().start(_cfg())
