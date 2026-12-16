"""Android driver: Appium + UIAutomator2.

The Appium client is synchronous; every call runs in a worker thread. ``parse_uiautomator_xml`` is a pure
function so it can be unit-tested against recorded XML dumps without an emulator.
"""

from __future__ import annotations

import asyncio
import base64
import re
import time
import xml.etree.ElementTree as ET
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

from qa_agent.config import AppConfig, Platform, get_settings
from qa_agent.drivers.base import (
    Action,
    ActionResult,
    Artifacts,
    DriverError,
    DriverUnavailableError,
    LogEntry,
    Observation,
)
from qa_agent.drivers.ui_tree import Bounds, UIElement, find_element, tree_hash
from qa_agent.safety import resolve_placeholders

_BOUNDS = re.compile(r"\[(-?\d+),(-?\d+)\]\[(-?\d+),(-?\d+)\]")

CLASS_ROLE: list[tuple[str, str]] = [
    ("EditText", "textbox"),
    ("AutoCompleteTextView", "textbox"),
    ("ImageButton", "button"),
    ("Button", "button"),
    ("CheckBox", "checkbox"),
    ("RadioButton", "radio"),
    ("Switch", "switch"),
    ("ToggleButton", "switch"),
    ("Spinner", "combobox"),
    ("SeekBar", "slider"),
    ("ProgressBar", "progressbar"),
    ("ImageView", "image"),
    ("TextView", "text"),
    ("RecyclerView", "list"),
    ("ListView", "list"),
    ("GridView", "list"),
    ("ScrollView", "scrollview"),
    ("WebView", "webview"),
    ("TabWidget", "tablist"),
    ("Toolbar", "toolbar"),
]

KEEP_ROLES = {
    "textbox",
    "button",
    "checkbox",
    "radio",
    "switch",
    "combobox",
    "slider",
    "progressbar",
    "image",
    "text",
    "list",
    "scrollview",
    "webview",
    "tablist",
    "toolbar",
}


def parse_bounds(raw: str | None) -> Bounds:
    m = _BOUNDS.match(raw or "")
    if not m:
        return Bounds()
    x1, y1, x2, y2 = (int(v) for v in m.groups())
    return Bounds(x=x1, y=y1, width=x2 - x1, height=y2 - y1)


def _role_for(cls: str, clickable: bool) -> str:
    short = cls.rsplit(".", 1)[-1]
    for suffix, role in CLASS_ROLE:
        if short.endswith(suffix):
            if role == "text" and clickable:
                return "button"
            if role == "image" and clickable:
                return "button"
            return role
    return "button" if clickable else "group"


def _truthy(v: str | None) -> bool:
    return (v or "").lower() == "true"


def parse_uiautomator_xml(xml: str, max_elements: int = 400) -> list[UIElement]:
    """Convert a UIAutomator2 page-source dump into the normalized tree.

    Layout-only containers (FrameLayout/LinearLayout… with no text, not clickable) are collapsed: their children
    are hoisted to the nearest kept ancestor. Every element keeps an absolute ``xpath`` in ``extra`` for actions.
    """
    try:
        root = ET.fromstring(xml)
    except ET.ParseError as e:
        raise DriverError(f"Invalid UIAutomator XML: {e}") from e
    counter = 0

    def walk(node: ET.Element, xpath: str, out: list[UIElement]) -> None:
        nonlocal counter
        if counter >= max_elements:
            return
        a = node.attrib
        cls = a.get("class", node.tag)
        displayed = a.get("displayed", "true") != "false"
        bounds = parse_bounds(a.get("bounds"))
        clickable = _truthy(a.get("clickable")) or _truthy(a.get("long-clickable"))
        checkable = _truthy(a.get("checkable"))
        role = _role_for(cls, clickable)
        text = (a.get("text") or "").strip()
        desc = (a.get("content-desc") or "").strip()
        rid = a.get("resource-id") or ""
        hint = (a.get("hint") or "").strip()
        password = _truthy(a.get("password"))
        el: UIElement | None = None
        visible = displayed and bounds.width > 0 and bounds.height > 0
        keep = visible and (role in KEEP_ROLES or clickable or checkable or bool(text) or bool(desc))
        if keep:
            counter += 1
            editable = role == "textbox"
            label = desc or (text if role not in ("textbox",) else "") or hint
            if not label and editable and rid:
                label = ""
            value: str | None = None
            if editable:
                value = "••••" if password and text else (text if text != hint else "")
            el = UIElement(
                id=f"e{counter}",
                role="checkbox" if checkable and role in ("button", "group") else role,
                label=label,
                text=text if (text and text != label and not editable) else "",
                value=value,
                bounds=bounds,
                enabled=a.get("enabled", "true") != "false",
                focused=_truthy(a.get("focused")),
                clickable=clickable or checkable or editable,
                editable=editable,
                extra={
                    "class_name": cls,
                    "resource_id": rid.split("/", 1)[-1] if rid else "",
                    "resource_id_full": rid,
                    "package": a.get("package", ""),
                    "content_desc": desc,
                    "xpath": xpath,
                    "checked": _truthy(a.get("checked")) if checkable else None,
                    "scrollable": _truthy(a.get("scrollable")),
                    "busy": role == "progressbar" or None,
                    "missing_label": (role in ("button", "image") and clickable and not desc and not text)
                    or (editable and not desc and not hint),
                },
            )
        target = el.children if el is not None else out
        # index children per class for absolute xpaths
        seen: dict[str, int] = {}
        for child in list(node):
            ccls = child.attrib.get("class", child.tag)
            seen[ccls] = seen.get(ccls, 0) + 1
            walk(child, f"{xpath}/{ccls}[{seen[ccls]}]", target)
        if el is not None:
            out.append(el)

    roots: list[UIElement] = []
    seen_root: dict[str, int] = {}
    for child in list(root):
        ccls = child.attrib.get("class", child.tag)
        seen_root[ccls] = seen_root.get(ccls, 0) + 1
        walk(child, f"/hierarchy/{ccls}[{seen_root[ccls]}]", roots)
    return roots


CRASH_PATTERNS = [
    re.compile(r"FATAL EXCEPTION"),
    re.compile(r"AndroidRuntime.*(Exception|Error)"),
    re.compile(r"Process: [\w.]+, PID: \d+"),
]
ANR_PATTERN = re.compile(r"ANR in ([\w.]+)")


def logcat_level(raw_level: str) -> str:
    lv = (raw_level or "").upper()
    if lv.startswith(("F", "A")) or lv == "FATAL":
        return "fatal"
    if lv.startswith("E") or lv == "SEVERE":
        return "error"
    if lv.startswith("W"):
        return "warning"
    return "info"


class AndroidDriver:
    platform: Platform = "android"
    capabilities: set[str] = {
        "back",
        "rotate",
        "background_app",
        "set_network",
        "swipe",
        "long_press",
        "logcat",
        "screenshot",
        "video",
    }

    def __init__(
        self,
        run_dir: Path | None = None,
        record_video: bool = True,
        secret_names: list[str] | None = None,
        secret_values: Mapping[str, str | Callable[[], str]] | None = None,
        appium_driver: Any = None,
    ) -> None:
        self.run_dir = run_dir
        self.record_video = record_video
        self.secret_names = secret_names
        self.secret_values = secret_values
        self.app: AppConfig | None = None
        self._driver = appium_driver  # injectable for tests
        self._last_tree: list[UIElement] = []
        self._logcat_lines: list[str] = []
        self._video_path: Path | None = None
        self._logcat_path: Path | None = None
        self._orientation = "PORTRAIT"
        self._device_info: dict[str, Any] = {}
        self._last_hash = ""

    # ---------------------------------------------------------------- lifecycle

    async def start(self, app_config: AppConfig) -> None:
        if not app_config.android:
            raise DriverError(f"App '{app_config.name}' has no android configuration")
        self.app = app_config
        cfg = app_config.android
        if self._driver is None:
            url = cfg.appium_url or get_settings().appium_url
            await self._check_appium(url)
            self._driver = await asyncio.to_thread(self._connect, url)
        if self.record_video:
            try:
                await asyncio.to_thread(self._driver.start_recording_screen)
            except Exception:
                self.record_video = False
        try:
            caps = getattr(self._driver, "capabilities", {}) or {}
            self._device_info = {
                "device": caps.get("deviceName") or cfg.device_name,
                "platform_version": caps.get("platformVersion") or cfg.platform_version,
                "screen": caps.get("deviceScreenSize"),
            }
        except Exception:
            self._device_info = {"device": cfg.device_name}

    async def _check_appium(self, url: str) -> None:
        import httpx

        try:
            async with httpx.AsyncClient(timeout=3) as c:
                r = await c.get(url.rstrip("/") + "/status")
                r.raise_for_status()
        except Exception as e:
            raise DriverUnavailableError(
                f"Appium server is not reachable at {url} ({type(e).__name__}). Start an emulator and run "
                "`appium` (npm i -g appium && appium driver install uiautomator2). See README → Android setup."
            ) from e

    def _connect(self, url: str) -> Any:
        try:
            from appium import webdriver
            from appium.options.android import UiAutomator2Options
        except ImportError as e:  # pragma: no cover
            raise DriverUnavailableError("Appium-Python-Client is not installed") from e
        assert self.app and self.app.android
        cfg = self.app.android
        opts = UiAutomator2Options()
        opts.platform_name = "Android"
        opts.automation_name = "UiAutomator2"
        opts.device_name = cfg.device_name
        if cfg.platform_version:
            opts.platform_version = cfg.platform_version
        if cfg.apk_path:
            opts.app = str(Path(cfg.apk_path).resolve())
        opts.app_package = cfg.package
        if cfg.activity:
            opts.app_activity = cfg.activity
        opts.no_reset = cfg.no_reset
        opts.new_command_timeout = 300
        opts.set_capability("appium:autoGrantPermissions", True)
        try:
            return webdriver.Remote(url, options=opts)
        except Exception as e:
            raise DriverUnavailableError(f"Could not start Appium session: {e}") from e

    async def stop(self) -> None:
        if self._driver is None:
            return
        try:
            if self.record_video and self.run_dir:
                data = await asyncio.to_thread(self._driver.stop_recording_screen)
                if data:
                    self.run_dir.mkdir(parents=True, exist_ok=True)
                    self._video_path = self.run_dir / "screen.mp4"
                    self._video_path.write_bytes(base64.b64decode(data))
        except Exception:
            pass
        self._flush_logcat()
        try:
            await asyncio.to_thread(self._driver.quit)
        finally:
            self._driver = None

    async def reset(self) -> None:
        assert self.app and self.app.android
        pkg = self.app.android.package
        try:
            await asyncio.to_thread(self._driver.execute_script, "mobile: clearApp", {"appId": pkg})
        except Exception:
            await asyncio.to_thread(self._driver.terminate_app, pkg)
        await asyncio.to_thread(self._driver.activate_app, pkg)

    async def collect_artifacts(self, run_dir: Path) -> Artifacts:
        self._flush_logcat(run_dir)
        return Artifacts(video=self._video_path, logcat=self._logcat_path)

    def _flush_logcat(self, run_dir: Path | None = None) -> None:
        d = run_dir or self.run_dir
        if d and self._logcat_lines:
            d.mkdir(parents=True, exist_ok=True)
            self._logcat_path = d / "logcat.txt"
            with self._logcat_path.open("a", encoding="utf-8") as f:
                f.write("\n".join(self._logcat_lines) + "\n")
            self._logcat_lines = []

    def environment(self) -> dict[str, Any]:
        assert self.app and self.app.android
        return {
            "platform": "android",
            "device": self._device_info.get("device"),
            "os_version": self._device_info.get("platform_version"),
            "screen": self._device_info.get("screen"),
            "package": self.app.android.package,
            "app_version": self.app.app_version,
        }

    # ---------------------------------------------------------------- observe

    def _read_logcat(self) -> list[LogEntry]:
        try:
            raw = self._driver.get_log("logcat")
        except Exception:
            return []
        out: list[LogEntry] = []
        for entry in raw or []:
            msg = str(entry.get("message", ""))
            self._logcat_lines.append(msg)
            out.append(
                LogEntry(
                    level=logcat_level(str(entry.get("level", ""))),
                    text=msg,
                    source="logcat",
                    timestamp=float(entry.get("timestamp", time.time() * 1000)) / 1000,
                )
            )
        return out

    async def observe(self, screenshot: bool = True) -> Observation:
        if self._driver is None:
            raise DriverError("driver not started")
        assert self.app and self.app.android
        t0 = time.monotonic()
        # stability: wait for two identical consecutive page sources (or timeout)
        xml = await asyncio.to_thread(lambda: self._driver.page_source)
        stable = False
        deadline = t0 + self.app.android.slow_transition_ms / 1000 + 1.5
        while time.monotonic() < deadline:
            await asyncio.sleep(0.3)
            xml2 = await asyncio.to_thread(lambda: self._driver.page_source)
            if xml2 == xml:
                stable = True
                break
            xml = xml2
        tree = parse_uiautomator_xml(xml)
        self._last_tree = tree
        shot = await asyncio.to_thread(self._driver.get_screenshot_as_png) if screenshot else None
        logs = await asyncio.to_thread(self._read_logcat)
        activity = package = None
        try:
            activity = await asyncio.to_thread(lambda: self._driver.current_activity)
            package = await asyncio.to_thread(lambda: self._driver.current_package)
        except Exception:
            pass
        perf: dict[str, Any] = {"transition_ms": (time.monotonic() - t0) * 1000}
        try:
            state = await asyncio.to_thread(self._driver.query_app_state, self.app.android.package)
            perf["app_state"] = int(state)
        except Exception:
            pass
        self._last_hash = tree_hash(tree)
        return Observation(
            platform="android",
            screenshot=shot,
            tree=tree,
            logs=logs,
            activity=activity,
            package=package,
            perf=perf,
            stable=stable,
            settle_ms=perf["transition_ms"],
            viewport=self._viewport(),
        )

    def _viewport(self) -> dict[str, int]:
        try:
            size = self._driver.get_window_size()
            return {"width": int(size["width"]), "height": int(size["height"])}
        except Exception:
            return {}

    # ---------------------------------------------------------------- act

    def _element(self, element_id: str) -> Any:
        el = find_element(self._last_tree, element_id)
        if el is None:
            raise DriverError(f"Unknown element {element_id}")
        from appium.webdriver.common.appiumby import AppiumBy

        return self._driver.find_element(AppiumBy.XPATH, el.extra["xpath"])

    def _center(self, element_id: str | None, x: float | None, y: float | None) -> tuple[int, int]:
        if element_id:
            el = find_element(self._last_tree, element_id)
            if el is None:
                raise DriverError(f"Unknown element {element_id}")
            cx, cy = el.bounds.center
            return int(cx), int(cy)
        if x is None or y is None:
            raise DriverError("need element_id or x,y")
        return int(x), int(y)

    async def act(self, action: Action) -> ActionResult:
        if self._driver is None:
            raise DriverError("driver not started")
        t0 = time.monotonic()
        before = None
        try:
            before = await asyncio.to_thread(lambda: self._driver.current_activity)
        except Exception:
            pass
        try:
            await asyncio.to_thread(self._act_sync, action)
            ok, err = True, None
        except DriverError as e:
            ok, err = False, str(e)
        except Exception as e:
            ok, err = False, f"{type(e).__name__}: {str(e).splitlines()[0][:300] if str(e) else ''}"
        after = None
        try:
            after = await asyncio.to_thread(lambda: self._driver.current_activity)
        except Exception:
            pass
        return ActionResult(
            ok=ok, error=err, duration_ms=(time.monotonic() - t0) * 1000, navigated=before != after
        )

    def _swipe_coords(self, direction: str, element_id: str | None) -> tuple[int, int, int, int]:
        if element_id:
            el = find_element(self._last_tree, element_id)
            b = el.bounds if el else None
        else:
            b = None
        if b is None:
            vp = self._viewport() or {"width": 1080, "height": 1920}
            b = Bounds(x=0, y=0, width=vp["width"], height=vp["height"])
        cx, cy = b.center
        dx, dy = b.width * 0.35, b.height * 0.3
        return {
            "up": (int(cx), int(cy + dy), int(cx), int(cy - dy)),
            "down": (int(cx), int(cy - dy), int(cx), int(cy + dy)),
            "left": (int(cx + dx), int(cy), int(cx - dx), int(cy)),
            "right": (int(cx - dx), int(cy), int(cx + dx), int(cy)),
        }[direction]

    def _act_sync(self, a: Any) -> None:
        d = self._driver
        t = a.type
        if t == "tap":
            x, y = self._center(a.element_id, a.x, a.y)
            for _ in range(a.repeat):
                d.execute_script("mobile: clickGesture", {"x": x, "y": y})
        elif t == "type":
            el = self._element(a.element_id)
            text = resolve_placeholders(a.text, self.secret_names, self.secret_values)
            if a.clear_first:
                el.clear()
            el.send_keys(text)
            if a.submit:
                d.press_keycode(66)  # KEYCODE_ENTER
        elif t == "clear":
            self._element(a.element_id).clear()
        elif t in ("swipe", "scroll"):
            direction = a.direction
            if t == "scroll":  # scroll down == finger swipes up
                direction = {"down": "up", "up": "down", "left": "right", "right": "left"}[direction]
            x1, y1, x2, y2 = self._swipe_coords(direction, a.element_id)
            d.swipe(x1, y1, x2, y2, 400)
        elif t == "long_press":
            x, y = self._center(a.element_id, a.x, a.y)
            d.execute_script("mobile: longClickGesture", {"x": x, "y": y, "duration": a.duration_ms})
        elif t == "back":
            d.back()
        elif t == "wait":
            time.sleep((a.ms or 500) / 1000)
        elif t == "rotate":
            current = str(getattr(d, "orientation", self._orientation)).upper()
            target = {"portrait": "PORTRAIT", "landscape": "LANDSCAPE"}.get(a.orientation)
            if target is None:
                target = "LANDSCAPE" if current == "PORTRAIT" else "PORTRAIT"
            d.orientation = target
            self._orientation = target
        elif t == "background_app":
            d.background_app(a.seconds)
        elif t == "set_network":
            # Appium ConnectionType bitmask: 0 none, 2 wifi, 4 data, 6 all
            if a.mode == "offline":
                d.set_network_connection(0)
            elif a.mode == "online":
                d.set_network_connection(6)
                try:
                    d.set_network_speed("full")
                except Exception:
                    pass
            else:
                d.set_network_connection(6)
                try:
                    d.set_network_speed("gprs")  # emulator only
                except Exception as e:
                    raise DriverError(f"slow network emulation needs an emulator: {e}") from e
        elif t == "done":
            return
        else:
            raise DriverError(f"action '{t}' is not supported on android")
