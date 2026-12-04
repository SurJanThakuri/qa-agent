"""The core driver abstraction: observations, actions and the ``Driver`` protocol."""

from __future__ import annotations

import time
from pathlib import Path
from typing import Annotated, Any, Literal, Protocol, runtime_checkable

from pydantic import BaseModel, Field, TypeAdapter

from qa_agent.config import AppConfig, Platform
from qa_agent.drivers.ui_tree import UIElement, structure_fingerprint, tree_hash


class DriverError(RuntimeError):
    """A driver failed in a way the agent loop may recover from (e.g. via reset)."""


class DriverUnavailableError(DriverError):
    """A required external dependency (browser, Appium server, emulator) is missing."""


# ------------------------------------------------------------------ observation


class LogEntry(BaseModel):
    level: str  # error | warning | info | debug | fatal
    text: str
    source: str = "console"  # console | pageerror | logcat | dialog | driver
    timestamp: float = Field(default_factory=time.time)
    location: str | None = None


class NetworkEntry(BaseModel):
    method: str = "GET"
    url: str
    status: int | None = None
    failure: str | None = None
    duration_ms: float | None = None
    resource_type: str | None = None
    timestamp: float = Field(default_factory=time.time)


class Observation(BaseModel):
    platform: Platform
    screenshot: bytes | None = None
    tree: list[UIElement] = Field(default_factory=list)
    logs: list[LogEntry] = Field(default_factory=list)
    network: list[NetworkEntry] = Field(default_factory=list)
    url: str | None = None
    activity: str | None = None
    package: str | None = None
    title: str | None = None
    viewport: dict[str, int] = Field(default_factory=dict)
    perf: dict[str, Any] = Field(default_factory=dict)
    stable: bool = True
    settle_ms: float = 0
    timestamp: float = Field(default_factory=time.time)

    @property
    def location(self) -> str:
        if self.url:
            from urllib.parse import urlparse

            u = urlparse(self.url)
            return u.path + (f"?{u.query}" if u.query else "")
        return self.activity or ""

    @property
    def tree_hash(self) -> str:
        return tree_hash(self.tree)

    @property
    def fingerprint(self) -> str:
        return structure_fingerprint(self.tree, self.location)


# ---------------------------------------------------------------------- actions


class _A(BaseModel):
    model_config = {"extra": "forbid"}


class TapAction(_A):
    type: Literal["tap"] = "tap"
    element_id: str | None = None
    x: float | None = None
    y: float | None = None
    repeat: int = Field(1, ge=1, le=10, description="tap N times rapidly (double tap / rapid repeat)")


class TypeAction(_A):
    type: Literal["type"] = "type"
    element_id: str
    text: str
    submit: bool = False
    clear_first: bool = True


class ClearAction(_A):
    type: Literal["clear"] = "clear"
    element_id: str


class ScrollAction(_A):
    type: Literal["scroll"] = "scroll"
    direction: Literal["up", "down", "left", "right"] = "down"
    element_id: str | None = None


class SwipeAction(_A):
    type: Literal["swipe"] = "swipe"
    direction: Literal["up", "down", "left", "right"] = "up"
    element_id: str | None = None


class LongPressAction(_A):
    type: Literal["long_press"] = "long_press"
    element_id: str | None = None
    x: float | None = None
    y: float | None = None
    duration_ms: int = 1000


class BackAction(_A):
    type: Literal["back"] = "back"


class WaitAction(_A):
    type: Literal["wait"] = "wait"
    ms: int | None = Field(None, ge=0, le=30000)
    until_stable: bool = False


class NavigateAction(_A):
    type: Literal["navigate"] = "navigate"
    url: str


class RefreshAction(_A):
    type: Literal["refresh"] = "refresh"


class RotateAction(_A):
    type: Literal["rotate"] = "rotate"
    orientation: Literal["portrait", "landscape", "toggle"] = "toggle"


class BackgroundAppAction(_A):
    type: Literal["background_app"] = "background_app"
    seconds: float = 3


class SetNetworkAction(_A):
    type: Literal["set_network"] = "set_network"
    mode: Literal["offline", "slow", "online"]


class DoneAction(_A):
    type: Literal["done"] = "done"
    reason: str = ""


Action = Annotated[
    TapAction
    | TypeAction
    | ClearAction
    | ScrollAction
    | SwipeAction
    | LongPressAction
    | BackAction
    | WaitAction
    | NavigateAction
    | RefreshAction
    | RotateAction
    | BackgroundAppAction
    | SetNetworkAction
    | DoneAction,
    Field(discriminator="type"),
]
ActionAdapter: TypeAdapter[Action] = TypeAdapter(Action)

ACTION_TYPES = [
    "tap",
    "type",
    "clear",
    "scroll",
    "swipe",
    "long_press",
    "back",
    "wait",
    "navigate",
    "refresh",
    "rotate",
    "background_app",
    "set_network",
    "done",
]

# action type -> capability the driver must declare. Actions not listed need no capability.
ACTION_CAPABILITY: dict[str, str] = {
    "navigate": "navigate_url",
    "refresh": "refresh",
    "back": "back",
    "rotate": "rotate",
    "background_app": "background_app",
    "set_network": "set_network",
    "swipe": "swipe",
    "long_press": "long_press",
}


def parse_action(data: dict[str, Any]) -> Action:
    return ActionAdapter.validate_python(data)


def missing_capability(action: BaseModel, capabilities: set[str]) -> str | None:
    cap = ACTION_CAPABILITY.get(getattr(action, "type", ""))
    if cap and cap not in capabilities:
        return cap
    return None


def describe_action(action: BaseModel, tree: list[UIElement] | None = None) -> str:
    """Human-readable one-liner, used in step logs and repro steps."""
    from qa_agent.drivers.ui_tree import find_element

    d = action.model_dump()
    t = d["type"]

    def target() -> str:
        eid = d.get("element_id")
        if eid and tree is not None:
            el = find_element(tree, eid)
            if el:
                return f'the {el.role} "{el.name[:60]}"' if el.name else f"the {el.role}"
        if eid:
            return f"element {eid}"
        if d.get("x") is not None:
            return f"point ({d['x']:.0f}, {d['y']:.0f})"
        return "the screen"

    if t == "tap":
        times = f" {d['repeat']} times rapidly" if d.get("repeat", 1) > 1 else ""
        return f"Tap {target()}{times}"
    if t == "type":
        txt = d["text"]
        shown = txt if len(txt) <= 60 else txt[:57] + f"… ({len(txt)} chars)"
        return f'Type "{shown}" into {target()}' + (" and submit" if d.get("submit") else "")
    if t == "clear":
        return f"Clear {target()}"
    if t in ("scroll", "swipe"):
        return f"{t.capitalize()} {d['direction']}" + (f" in {target()}" if d.get("element_id") else "")
    if t == "long_press":
        return f"Long-press {target()}"
    if t == "back":
        return "Press Back"
    if t == "wait":
        return "Wait until the screen is stable" if d.get("until_stable") else f"Wait {d.get('ms') or 0} ms"
    if t == "navigate":
        return f"Open URL {d['url']}"
    if t == "refresh":
        return "Refresh the page"
    if t == "rotate":
        return f"Rotate the device ({d['orientation']})"
    if t == "background_app":
        return f"Send the app to background for {d['seconds']}s and resume"
    if t == "set_network":
        return f"Set network to {d['mode']}"
    if t == "done":
        return f"Finish ({d.get('reason', '')})"
    return t


class ActionResult(BaseModel):
    ok: bool = True
    error: str | None = None
    duration_ms: float = 0
    navigated: bool = False
    details: dict[str, Any] = Field(default_factory=dict)


class Artifacts(BaseModel):
    video: Path | None = None
    har: Path | None = None
    logcat: Path | None = None
    extra: dict[str, Path] = Field(default_factory=dict)


@runtime_checkable
class Driver(Protocol):
    platform: Platform
    capabilities: set[str]

    async def start(self, app_config: AppConfig) -> None: ...
    async def observe(self) -> Observation: ...
    async def act(self, action: Action) -> ActionResult: ...
    async def reset(self) -> None: ...
    async def stop(self) -> None: ...
    async def collect_artifacts(self, run_dir: Path) -> Artifacts: ...

    def environment(self) -> dict[str, Any]:
        """Environment info for repro steps (browser/device, viewport, app url/version)."""
        ...
