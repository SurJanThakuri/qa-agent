"""Platform drivers."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from qa_agent.config import Platform
from qa_agent.drivers.base import Driver


def create_driver(platform: Platform, run_dir: Path | None = None, **kwargs: Any) -> Driver:
    if platform == "web":
        from qa_agent.drivers.web import WebDriver

        return WebDriver(run_dir=run_dir, **kwargs)
    if platform == "android":
        from qa_agent.drivers.android import AndroidDriver

        kwargs.pop("headless", None)
        kwargs.pop("on_blocked_navigation", None)
        return AndroidDriver(run_dir=run_dir, **kwargs)
    if platform == "ios":
        from qa_agent.drivers.ios import IOSDriver

        return IOSDriver(run_dir=run_dir, **kwargs)
    raise ValueError(f"unknown platform {platform}")
