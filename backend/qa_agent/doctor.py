"""Environment checks for `qa doctor` and the dashboard Settings page."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from typing import Any

import httpx

from qa_agent.config import get_settings


def _check(name: str, ok: bool | None, detail: str, fix: str = "", required: bool = True) -> dict[str, Any]:
    # ok: True pass, False fail, None warning/optional-missing
    return {"name": name, "ok": ok, "detail": detail, "fix": fix, "required": required}


def check_python() -> dict[str, Any]:
    v = sys.version_info
    return _check(
        "Python",
        v >= (3, 11),
        f"{v.major}.{v.minor}.{v.micro}",
        "Install Python 3.11+ (uv python install 3.12)",
    )


def check_playwright() -> dict[str, Any]:
    try:
        from playwright.sync_api import sync_playwright

        with sync_playwright() as p:
            path = p.chromium.executable_path
        ok = os.path.exists(path)
        return _check(
            "Playwright Chromium",
            ok,
            path if ok else "browser not installed",
            "cd backend && uv run playwright install chromium",
        )
    except Exception as e:
        return _check(
            "Playwright Chromium",
            False,
            f"{type(e).__name__}: {e}",
            "cd backend && uv sync && uv run playwright install chromium",
        )


def check_api_key() -> dict[str, Any]:
    s = get_settings()
    if s.anthropic_key_present:
        src = "saved in the dashboard" if s.anthropic_key_source == "settings" else "from the environment"
        return _check(
            "Anthropic API key", True, f"set ({src}, ends {s.anthropic_key_hint or '--'}; model {s.model})"
        )
    return _check(
        "Anthropic API key",
        None,
        "not set — runs use the offline heuristic explorer (no semantic judgments)",
        "add it in the dashboard: Settings → AI model key",
        required=False,
    )


def check_appium() -> dict[str, Any]:
    url = get_settings().appium_url
    try:
        r = httpx.get(url.rstrip("/") + "/status", timeout=2)
        r.raise_for_status()
        ver = r.json().get("value", {}).get("build", {}).get("version", "?")
        return _check("Appium server", True, f"{url} (v{ver})", required=False)
    except Exception:
        return _check(
            "Appium server",
            None,
            f"not reachable at {url} (Android only)",
            "npm i -g appium && appium driver install uiautomator2 && appium",
            required=False,
        )


def check_adb() -> dict[str, Any]:
    adb = shutil.which("adb")
    if not adb:
        return _check(
            "adb / emulator",
            None,
            "adb not found (Android only)",
            "Install Android SDK platform-tools and an emulator (see README)",
            required=False,
        )
    try:
        out = subprocess.run([adb, "devices"], capture_output=True, text=True, timeout=10).stdout
        devices = [ln.split()[0] for ln in out.splitlines()[1:] if ln.strip().endswith("device")]
        if devices:
            return _check("adb / emulator", True, f"devices: {', '.join(devices)}", required=False)
        return _check(
            "adb / emulator",
            None,
            "adb found, no device/emulator running",
            "emulator -avd <name>",
            required=False,
        )
    except Exception as e:
        return _check("adb / emulator", None, f"adb failed: {e}", required=False)


def check_database() -> dict[str, Any]:
    try:
        from sqlalchemy import text

        from qa_agent.db.session import get_engine

        with get_engine().connect() as c:
            c.execute(text("select 1"))
        return _check("Database", True, get_settings().db_url)
    except Exception as e:
        return _check("Database", False, str(e), "check QA_AGENT_DATABASE_URL / data dir permissions")


def check_frontend() -> dict[str, Any]:
    dist = get_settings().frontend_dist
    if (dist / "index.html").exists():
        return _check("Dashboard build", True, str(dist), required=False)
    return _check(
        "Dashboard build",
        None,
        "not built (dev server via `make dev` still works)",
        "cd frontend && npm install && npm run build",
        required=False,
    )


def check_ios() -> dict[str, Any]:
    return _check(
        "iOS (XCUITest)", None, "planned — not implemented (see README → iOS roadmap)", required=False
    )


def run_checks(include_slow: bool = True) -> list[dict[str, Any]]:
    checks = [check_python(), check_database(), check_api_key()]
    if include_slow:
        checks.append(check_playwright())
    checks += [check_appium(), check_adb(), check_frontend(), check_ios()]
    return checks
