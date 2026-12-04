"""iOS driver (Appium + XCUITest) — planned, not implemented.

The class exists so the platform enum, configs, DB and UI can already accept ``ios``. Implementing it requires a
macOS runner with Xcode, a booted simulator or a provisioned device, Appium's ``xcuitest`` driver and
WebDriverAgent. See README → "iOS roadmap" for the plan (XCUITest XML → ``UIElement`` mapping, logs via
``syslog``, crash reports via ``mobile: listCrashReports``).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from qa_agent.config import AppConfig, Platform
from qa_agent.drivers.base import Action, ActionResult, Artifacts, Observation

MESSAGE = "iOS support planned"


class IOSDriver:
    platform: Platform = "ios"
    capabilities: set[str] = {"back", "rotate", "background_app", "swipe", "long_press"}

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        pass

    async def start(self, app_config: AppConfig) -> None:
        raise NotImplementedError(MESSAGE)

    async def observe(self) -> Observation:
        raise NotImplementedError(MESSAGE)

    async def act(self, action: Action) -> ActionResult:
        raise NotImplementedError(MESSAGE)

    async def reset(self) -> None:
        raise NotImplementedError(MESSAGE)

    async def stop(self) -> None:
        raise NotImplementedError(MESSAGE)

    async def collect_artifacts(self, run_dir: Path) -> Artifacts:
        raise NotImplementedError(MESSAGE)

    def environment(self) -> dict[str, Any]:
        raise NotImplementedError(MESSAGE)
