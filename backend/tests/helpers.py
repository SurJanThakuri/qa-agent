"""Shared helpers for agent integration tests."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from qa_agent.agent.heuristic import best_match
from qa_agent.agent.llm import LLMClient, LLMRequest
from qa_agent.agent.loop import AgentSession, RunControl, SessionConfig
from qa_agent.config import AppConfig, Budgets, DestructiveRules, TestAccount, WebConfig
from qa_agent.drivers.web import WebDriver


def demo_app(url: str, mode: str = "ask", keywords: list[str] | None = None) -> AppConfig:
    rules = DestructiveRules(mode=mode, approval_timeout_s=5)  # type: ignore[arg-type]
    if keywords is not None:
        rules.keywords = keywords
    return AppConfig(
        name="buggy-shop",
        web=WebConfig(
            base_url=url, start_path="/login.html", stability_timeout_ms=2000, stability_quiet_ms=250
        ),
        test_accounts=[
            TestAccount(name="shopper", username_env="QA_DEMO_USER", password_env="QA_DEMO_PASSWORD")
        ],
        destructive=rules,
    )


def make_session(
    app: AppConfig,
    llm: LLMClient,
    run_dir: Path,
    max_steps: int = 20,
    events: list[dict[str, Any]] | None = None,
    control: RunControl | None = None,
    headless_ci: bool = False,
    known: list[dict[str, Any]] | None = None,
) -> AgentSession:
    async def sink(e: dict[str, Any]) -> None:
        if events is not None:
            events.append(e)

    drv = WebDriver(run_dir=run_dir, secret_names=app.secret_env_names(), record_video=False)
    return AgentSession(
        drv,
        llm,
        app,
        SessionConfig(
            budgets=Budgets(max_steps=max_steps, max_minutes=5),
            run_dir=run_dir,
            headless_ci=headless_ci,
            known_issues=known or [],
        ),
        sink=sink,
        control=control,
    )


def find(req: LLMRequest, target: str, editable: bool | None = None) -> str:
    el = best_match(req.context["tree"], target, editable=editable)
    assert el is not None, f"{target!r} not on screen ({req.context.get('url')})"
    return el.id


def act(action: dict[str, Any], why: str = "test") -> dict[str, Any]:
    return {"tool": "perform_action", "input": {"action": action, "reasoning": why}}
