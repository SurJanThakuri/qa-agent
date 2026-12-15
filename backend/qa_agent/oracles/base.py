"""Oracle protocol: inspect an observation (plus context) and return findings."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Protocol

from qa_agent.config import AppConfig, Settings
from qa_agent.drivers.base import ActionResult, Observation
from qa_agent.drivers.ui_tree import screen_name
from qa_agent.reporting.findings import Evidence, Finding

if TYPE_CHECKING:
    from qa_agent.agent.llm import LLMClient


@dataclass
class OracleContext:
    obs: Observation
    prev_obs: Observation | None
    app: AppConfig
    settings: Settings
    step_index: int
    is_new_screen: bool
    screenshot_path: str | None = None
    last_action: Any = None  # drivers.base action model
    last_action_element: Any = None  # UIElement targeted by last action (from the previous tree)
    last_result: ActionResult | None = None
    driver: Any = None
    llm: LLMClient | None = None
    state: dict[str, Any] = field(default_factory=dict)  # per-run scratch space shared across steps

    @property
    def fingerprint(self) -> str:
        return self.obs.fingerprint

    @property
    def is_error_page(self) -> bool:
        """The current page's own document request failed (404/500 page). Page-level checks (a11y, dead end,
        layout) would only describe the server's error page, so they are skipped; the network oracle reports it."""
        errors: set[str] = self.state.setdefault("error_pages", set())
        for n in self.obs.network:
            if n.resource_type == "document" and n.status is not None and n.status >= 400 and n.url:
                errors.add(n.url.split("#", 1)[0])
        url = self.obs.url
        return url is not None and url.split("#", 1)[0] in errors

    def finding(self, oracle: str, **kw: Any) -> Finding:
        """Create a finding pre-filled with screen info and screenshot evidence."""
        ev = kw.pop("evidence", None) or Evidence()
        if ev.screenshot is None:
            ev.screenshot = self.screenshot_path
        if ev.url is None:
            ev.url = self.obs.url or self.obs.activity
        return Finding(
            oracle=oracle,
            screen_fingerprint=self.fingerprint,
            screen_name=screen_name(self.obs.tree, self.obs.location),
            url=self.obs.url or self.obs.activity,
            step_index=self.step_index,
            evidence=ev,
            **kw,
        )


class Oracle(Protocol):
    name: str
    platforms: set[str]

    async def check(self, ctx: OracleContext) -> list[Finding]: ...


async def run_oracles(oracles: list[Oracle], ctx: OracleContext) -> list[Finding]:
    out: list[Finding] = []
    for o in oracles:
        if ctx.obs.platform not in o.platforms:
            continue
        try:
            out.extend(await o.check(ctx))
        except Exception as e:  # an oracle must never kill the run
            ctx.state.setdefault("oracle_errors", []).append(f"{o.name}: {type(e).__name__}: {e}")
    return out


def default_oracles(platform: str, visual: bool = False) -> list[Oracle]:
    from qa_agent.oracles import android, common, web

    oracles: list[Oracle] = [*common.ORACLES]
    if visual:
        oracles.append(common.VisualAnomalyOracle())
    if platform == "web":
        oracles += web.ORACLES
    elif platform == "android":
        oracles += android.ORACLES
    return oracles
