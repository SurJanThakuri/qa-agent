"""Playwright web driver."""

from __future__ import annotations

import asyncio
import time
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any
from urllib.parse import urljoin

from qa_agent.config import AppConfig, Platform
from qa_agent.drivers.base import (
    Action,
    ActionResult,
    Artifacts,
    DriverError,
    DriverUnavailableError,
    LogEntry,
    NetworkEntry,
    Observation,
)
from qa_agent.drivers.ui_tree import UIElement, find_element
from qa_agent.safety import host_allowed, resolve_placeholders

SNAPSHOT_JS = (Path(__file__).parent / "web_snapshot.js").read_text(encoding="utf-8")

INIT_JS = """
(() => {
  window.__qaLastMutation = performance.now();
  const start = () => {
    try {
      new MutationObserver(() => { window.__qaLastMutation = performance.now(); })
        .observe(document, { subtree: true, childList: true, attributes: true, characterData: true });
    } catch (e) {}
  };
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start); else start();
  window.__qaLcp = null;
  try {
    new PerformanceObserver((l) => { const e = l.getEntries(); if (e.length) window.__qaLcp = e[e.length - 1].startTime; })
      .observe({ type: 'largest-contentful-paint', buffered: true });
  } catch (e) {}
})();
"""

PERF_JS = """
() => {
  const nav = performance.getEntriesByType('navigation')[0];
  const out = { lcp_ms: window.__qaLcp };
  if (nav) {
    out.load_ms = nav.loadEventEnd > 0 ? nav.loadEventEnd - nav.startTime : null;
    out.dom_content_loaded_ms = nav.domContentLoadedEventEnd - nav.startTime;
    out.ttfb_ms = nav.responseStart - nav.requestStart;
  }
  return out;
}
"""


class WebDriver:
    platform: Platform = "web"
    capabilities: set[str] = {
        "navigate_url",
        "back",
        "refresh",
        "console_logs",
        "network_logs",
        "set_network",
        "screenshot",
        "video",
        "har",
        "a11y_scan",
    }

    def __init__(
        self,
        run_dir: Path | None = None,
        headless: bool = True,
        record_video: bool = True,
        record_har: bool = True,
        secret_names: list[str] | None = None,
        secret_values: Mapping[str, str | Callable[[], str]] | None = None,
        on_blocked_navigation: Callable[[str], None] | None = None,
    ) -> None:
        self.run_dir = run_dir
        self.headless = headless
        self.record_video = record_video and run_dir is not None
        self.record_har = record_har and run_dir is not None
        self.secret_names = secret_names
        self.secret_values = secret_values
        self.on_blocked_navigation = on_blocked_navigation
        self.app: AppConfig | None = None
        self._pw: Any = None
        self._browser: Any = None
        self._context: Any = None
        self.page: Any = None
        self._logs: list[LogEntry] = []
        self._network: list[NetworkEntry] = []
        self._inflight: dict[Any, float] = {}
        self._last_tree: list[UIElement] = []
        self.blocked_urls: list[str] = []
        self._video_path: Path | None = None
        self._har_path: Path | None = None
        self._cdp: Any = None
        self._browser_version = ""

    # ------------------------------------------------------------------ lifecycle

    async def start(self, app_config: AppConfig) -> None:
        if not app_config.web:
            raise DriverError(f"App '{app_config.name}' has no web configuration")
        self.app = app_config
        try:
            from playwright.async_api import async_playwright
        except ImportError as e:  # pragma: no cover
            raise DriverUnavailableError("playwright is not installed (uv sync)") from e
        self._pw = await async_playwright().start()
        launcher = getattr(self._pw, app_config.web.browser)
        try:
            self._browser = await launcher.launch(headless=self.headless)
        except Exception as e:
            await self._pw.stop()
            raise DriverUnavailableError(
                f"Could not launch {app_config.web.browser}: {e}. Run `uv run playwright install chromium`."
            ) from e
        self._browser_version = f"{app_config.web.browser} {self._browser.version}"
        ctx_kwargs: dict[str, Any] = {
            "viewport": {"width": app_config.web.viewport.width, "height": app_config.web.viewport.height},
            "ignore_https_errors": True,
        }
        if self.run_dir:
            self.run_dir.mkdir(parents=True, exist_ok=True)
            if self.record_video:
                ctx_kwargs["record_video_dir"] = str(self.run_dir / "video")
                ctx_kwargs["record_video_size"] = ctx_kwargs["viewport"]
            if self.record_har:
                self._har_path = self.run_dir / "network.har"
                ctx_kwargs["record_har_path"] = str(self._har_path)
                ctx_kwargs["record_har_content"] = "omit"
        self._context = await self._browser.new_context(**ctx_kwargs)
        await self._context.add_init_script(INIT_JS)
        await self._context.route("**/*", self._route)
        self._context.on("page", self._on_new_page)
        self.page = await self._context.new_page()
        self._wire(self.page)
        await self._goto(app_config.web.base_url + app_config.web.start_path)

    async def stop(self) -> None:
        try:
            if self.page is not None and self.page.video:
                try:
                    self._video_path = Path(await self.page.video.path())
                except Exception:
                    self._video_path = None
            if self._context is not None:
                await self._context.close()
            if self._browser is not None:
                await self._browser.close()
        finally:
            if self._pw is not None:
                await self._pw.stop()
            self._pw = self._browser = self._context = self.page = None

    async def reset(self) -> None:
        assert self.app and self.app.web and self.page is not None
        await self._context.clear_cookies()
        try:
            await self._context.set_offline(False)
        except Exception:
            pass
        try:
            await self.page.evaluate(
                "() => { try { localStorage.clear(); sessionStorage.clear(); } catch (e) {} }"
            )
        except Exception:
            pass
        await self._goto(self.app.web.base_url + self.app.web.start_path)

    async def collect_artifacts(self, run_dir: Path) -> Artifacts:
        art = Artifacts()
        if self._video_path and self._video_path.exists():
            target = run_dir / "video.webm"
            if self._video_path != target:
                try:
                    self._video_path.replace(target)
                except OSError:
                    target = self._video_path
            art.video = target
        if self._har_path and self._har_path.exists():
            art.har = self._har_path
        return art

    def environment(self) -> dict[str, Any]:
        assert self.app and self.app.web
        return {
            "platform": "web",
            "browser": self._browser_version,
            "viewport": f"{self.app.web.viewport.width}x{self.app.web.viewport.height}",
            "app_url": self.app.web.base_url,
            "app_version": self.app.app_version,
        }

    # ------------------------------------------------------------------ events

    def _wire(self, page: Any) -> None:
        page.on("console", self._on_console)
        page.on(
            "pageerror",
            lambda exc: self._logs.append(LogEntry(level="error", text=str(exc), source="pageerror")),
        )
        page.on("request", self._on_request)
        page.on("requestfinished", self._on_request_done)
        page.on("requestfailed", self._on_request_failed)
        page.on("dialog", self._on_dialog)

    def _on_console(self, msg: Any) -> None:
        level = {"error": "error", "warning": "warning"}.get(msg.type, "info")
        loc = None
        try:
            location = msg.location
            if location and location.get("url"):
                loc = f"{location['url']}:{location.get('lineNumber', 0)}"
        except Exception:
            pass
        self._logs.append(LogEntry(level=level, text=msg.text, source="console", location=loc))

    def _on_request(self, req: Any) -> None:
        self._inflight[req] = time.monotonic()

    async def _on_request_done(self, req: Any) -> None:
        started = self._inflight.pop(req, None)
        status = None
        try:
            resp = await req.response()
            status = resp.status if resp else None
        except Exception:
            pass
        self._network.append(
            NetworkEntry(
                method=req.method,
                url=req.url,
                status=status,
                resource_type=req.resource_type,
                duration_ms=(time.monotonic() - started) * 1000 if started else None,
            )
        )

    def _on_request_failed(self, req: Any) -> None:
        started = self._inflight.pop(req, None)
        failure = req.failure or "failed"
        self._network.append(
            NetworkEntry(
                method=req.method,
                url=req.url,
                failure=str(failure),
                resource_type=req.resource_type,
                duration_ms=(time.monotonic() - started) * 1000 if started else None,
            )
        )

    async def _on_dialog(self, dialog: Any) -> None:
        self._logs.append(LogEntry(level="info", text=f"{dialog.type}: {dialog.message}", source="dialog"))
        try:
            await dialog.dismiss()
        except Exception:
            pass

    async def _on_new_page(self, page: Any) -> None:
        # popups / target=_blank: follow them if allowed, otherwise close
        if page is self.page:
            return
        self._wire(page)
        try:
            await page.wait_for_load_state("domcontentloaded", timeout=5000)
        except Exception:
            pass
        if host_allowed(page.url, self._allowed()):
            self.page = page
        else:
            await page.close()

    async def _route(self, route: Any) -> None:
        req = route.request
        if req.is_navigation_request() and not host_allowed(req.url, self._allowed()):
            self.blocked_urls.append(req.url)
            self._logs.append(
                LogEntry(level="warning", text=f"Blocked navigation to {req.url}", source="driver")
            )
            if self.on_blocked_navigation:
                self.on_blocked_navigation(req.url)
            await route.abort("blockedbyclient")
            return
        await route.continue_()

    def _allowed(self) -> list[str]:
        return self.app.allowed_hosts() if self.app else []

    # ------------------------------------------------------------------ observe

    async def wait_stable(self) -> tuple[bool, float]:
        """Wait until no requests are in flight and the DOM has been quiet for ``stability_quiet_ms``."""
        assert self.app and self.app.web
        quiet = self.app.web.stability_quiet_ms
        timeout = self.app.web.stability_timeout_ms / 1000
        start = time.monotonic()
        while True:
            elapsed = time.monotonic() - start
            try:
                since = await self.page.evaluate(
                    "() => performance.now() - (window.__qaLastMutation || 0)",
                )
            except Exception:
                since = 0
            if not self._inflight and since >= quiet:
                return True, elapsed * 1000
            if elapsed >= timeout:
                return False, elapsed * 1000
            await asyncio.sleep(0.1)

    async def observe(self, screenshot: bool = True) -> Observation:
        if self.page is None:
            raise DriverError("driver not started")
        stable, settle_ms = await self.wait_stable()
        try:
            snap = await self.page.evaluate(SNAPSHOT_JS, 400)
        except Exception as e:
            # navigation in progress -> retry once
            await asyncio.sleep(0.5)
            try:
                snap = await self.page.evaluate(SNAPSHOT_JS, 400)
            except Exception:
                raise DriverError(f"Could not snapshot page: {e}") from e
        tree = [UIElement.model_validate(n) for n in snap["tree"]]
        self._last_tree = tree
        shot = None
        if screenshot:
            try:
                shot = await self.page.screenshot(type="png")
            except Exception:
                shot = None
        try:
            perf = await self.page.evaluate(PERF_JS)
        except Exception:
            perf = {}
        logs, self._logs = self._logs, []
        net, self._network = self._network, []
        return Observation(
            platform="web",
            screenshot=shot,
            tree=tree,
            logs=logs,
            network=net,
            url=snap["url"],
            title=snap["title"],
            viewport=snap["viewport"],
            perf=perf or {},
            stable=stable,
            settle_ms=settle_ms,
        )

    async def evaluate(self, script: str, arg: Any = None) -> Any:
        return await self.page.evaluate(script, arg)

    # ------------------------------------------------------------------ act

    def _locator(self, element_id: str) -> Any:
        return self.page.locator(f'[data-qa-id="{element_id}"]').first

    async def _goto(self, url: str) -> None:
        try:
            await self.page.goto(url, wait_until="domcontentloaded", timeout=20000)
        except Exception as e:
            if "ERR_BLOCKED_BY_CLIENT" in str(e):
                raise DriverError(f"Navigation to {url} blocked: host not in allowed_hosts") from e
            raise DriverError(f"Navigation to {url} failed: {e}") from e

    async def act(self, action: Action) -> ActionResult:
        if self.page is None:
            raise DriverError("driver not started")
        t0 = time.monotonic()
        url_before = self.page.url
        try:
            await self._act(action)
            ok, err = True, None
        except DriverError as e:
            ok, err = False, str(e)
        except Exception as e:  # playwright timeouts, detached elements…
            ok, err = False, f"{type(e).__name__}: {str(e).splitlines()[0][:300]}"
        await asyncio.sleep(0.05)
        return ActionResult(
            ok=ok,
            error=err,
            duration_ms=(time.monotonic() - t0) * 1000,
            navigated=self.page.url != url_before,
        )

    async def _act(self, a: Any) -> None:
        t = a.type
        if t == "tap":
            if a.element_id:
                loc = self._locator(a.element_id)
                for i in range(a.repeat):
                    await loc.click(timeout=5000, no_wait_after=i < a.repeat - 1)
            elif a.x is not None and a.y is not None:
                for _ in range(a.repeat):
                    await self.page.mouse.click(a.x, a.y)
            else:
                raise DriverError("tap needs element_id or x,y")
        elif t == "type":
            loc = self._locator(a.element_id)
            text = resolve_placeholders(a.text, self.secret_names, self.secret_values)
            if a.clear_first:
                await loc.fill(text, timeout=5000)
            else:
                await loc.press_sequentially(text, timeout=10000)
            # fire change events for frameworks listening on 'change'
            await loc.dispatch_event("change")
            if a.submit:
                await loc.press("Enter")
        elif t == "clear":
            await self._locator(a.element_id).fill("", timeout=5000)
        elif t in ("scroll", "swipe"):
            dx, dy = {"up": (0, -500), "down": (0, 500), "left": (-500, 0), "right": (500, 0)}[a.direction]
            if t == "swipe":  # swipe up == scroll down
                dx, dy = -dx, -dy
            if a.element_id:
                await self._locator(a.element_id).evaluate(f"(el) => el.scrollBy({dx}, {dy})")
            else:
                await self.page.mouse.wheel(dx, dy)
        elif t == "long_press":
            if a.element_id:
                box = await self._locator(a.element_id).bounding_box()
                if not box:
                    raise DriverError(f"element {a.element_id} has no box")
                x, y = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
            else:
                x, y = a.x or 0, a.y or 0
            await self.page.mouse.move(x, y)
            await self.page.mouse.down()
            await asyncio.sleep(a.duration_ms / 1000)
            await self.page.mouse.up()
        elif t == "back":
            await self.page.go_back(wait_until="domcontentloaded", timeout=10000)
        elif t == "wait":
            if a.until_stable:
                await self.wait_stable()
            else:
                await asyncio.sleep((a.ms or 500) / 1000)
        elif t == "navigate":
            url = a.url
            if self.app and self.app.web and not url.startswith(("http://", "https://")):
                url = urljoin(self.app.web.base_url + "/", url.lstrip("/"))
            if not host_allowed(url, self._allowed()):
                self.blocked_urls.append(url)
                raise DriverError(f"Navigation to {url} refused: host not in allowed_hosts")
            await self._goto(url)
        elif t == "refresh":
            await self.page.reload(wait_until="domcontentloaded", timeout=15000)
        elif t == "set_network":
            await self._set_network(a.mode)
        elif t == "done":
            return
        else:
            raise DriverError(f"action '{t}' is not supported on web")

    async def _set_network(self, mode: str) -> None:
        if mode == "offline":
            await self._context.set_offline(True)
            return
        await self._context.set_offline(False)
        try:
            if self._cdp is None:
                self._cdp = await self._context.new_cdp_session(self.page)
            if mode == "slow":
                await self._cdp.send(
                    "Network.emulateNetworkConditions",
                    {
                        "offline": False,
                        "latency": 1500,
                        "downloadThroughput": 50000,
                        "uploadThroughput": 20000,
                    },
                )
            else:
                await self._cdp.send(
                    "Network.emulateNetworkConditions",
                    {"offline": False, "latency": 0, "downloadThroughput": -1, "uploadThroughput": -1},
                )
        except Exception as e:  # non-chromium browsers
            if mode == "slow":
                raise DriverError(f"slow network emulation unavailable: {e}") from e

    def element_box(self, element_id: str) -> dict[str, float] | None:
        el = find_element(self._last_tree, element_id)
        if not el:
            return None
        return el.bounds.model_dump()
