"""Agent loop integration tests: real web driver + demo app + mocked LLM."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

import httpx
import pytest
from helpers import act, demo_app, find, make_session

from qa_agent.agent.explorer import run_exploration
from qa_agent.agent.heuristic import HeuristicLLM
from qa_agent.agent.llm import AnthropicLLM, LLMError, LLMRequest, ScriptedLLM
from qa_agent.agent.loop import RunControl

pytestmark = pytest.mark.browser


@pytest.fixture(autouse=True)
def creds(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("QA_DEMO_USER", "test@shop.dev")
    monkeypatch.setenv("QA_DEMO_PASSWORD", "password123")


def scripted_login_then(*after: Any) -> Any:
    """Policy: log in, then run the given callables (each req -> response dict)."""
    plan = [
        lambda r: act({"type": "type", "element_id": find(r, "Email", True), "text": "{{env:QA_DEMO_USER}}"}),
        lambda r: act(
            {
                "type": "type",
                "element_id": find(r, "Password", True),
                "text": "{{env:QA_DEMO_PASSWORD}}",
                "submit": True,
            }
        ),
        *after,
    ]

    def policy(req: LLMRequest) -> Any:
        if plan:
            return plan.pop(0)(req)
        return {"tool": "finish", "input": {"summary": "done"}}

    return policy


async def test_explore_with_scripted_llm(demo_url: str, tmp_path: Path) -> None:
    events: list[dict[str, Any]] = []
    llm = ScriptedLLM(
        policy=scripted_login_then(
            lambda r: act({"type": "navigate", "url": "/product.html?id=1"}),
            lambda r: act({"type": "tap", "element_id": find(r, "Save for later")}, "try save for later"),
            lambda r: [
                {
                    "tool": "report_finding",
                    "input": {
                        "title": "Reviews section is empty",
                        "severity": "minor",
                        "category": "functional",
                        "description": "No reviews text rendered",
                        "expected": "Reviews count",
                        "actual": "Empty",
                        "confidence": 0.5,
                    },
                },
                act({"type": "rotate"}, "not supported on web"),
            ],
            lambda r: act({"type": "navigate", "url": "https://example.com/"}),
        ),
        cost_per_call=0.01,
    )
    s = make_session(demo_app(demo_url), llm, tmp_path, max_steps=12, events=events)
    await s.start()
    try:
        reason = await run_exploration(s, "Explore product page")
        await s.final_check()
    finally:
        await s.stop()
    assert reason == "finished"
    titles = [f.title for f in s.findings.findings]
    assert any("reading 'length'" in t for t in titles), titles  # BUG-04 (deterministic)
    noop = next(f for f in s.findings.findings if f.oracle == "no_op_action")  # BUG-06
    assert "Save for later" in noop.title
    assert any('Tap the button "Save for later"' in r for r in noop.repro_steps)
    assert any("Open URL /product.html?id=1" in r for r in noop.repro_steps)
    llm_f = next(f for f in s.findings.findings if f.source == "llm-judgment")
    assert llm_f.needs_review and llm_f.evidence.screenshot
    # rejected actions: capability + allowed hosts
    rejected = [st for st in s.steps if st.error and st.error.startswith("rejected")]
    assert any("does not support 'rotate'" in (st.error or "") for st in rejected)
    assert any("outside the allowed hosts" in (st.error or "") for st in rejected)
    assert any("rejected" in fb for req in llm.requests[-2:] for fb in req.context["feedback"])
    # persistence + secrets never stored
    lines = (tmp_path / "steps.jsonl").read_text(encoding="utf-8")
    assert "password123" not in lines and "{{env:QA_DEMO_PASSWORD}}" in lines
    for st in s.steps:
        assert st.screenshot and (tmp_path / st.screenshot).exists()
    assert any(e["type"] == "finding" for e in events) and any(e["type"] == "step" for e in events)
    assert s.usage.cost_usd == pytest.approx(0.01 * len(llm.requests))
    # the LLM got the UI tree and attack ideas, never the raw secret
    txt = json.dumps(llm.requests[0].messages)
    assert "[e" in txt and "password123" not in txt


async def test_budget_and_cancel(demo_url: str, tmp_path: Path) -> None:
    llm = ScriptedLLM(policy=lambda r: act({"type": "wait", "ms": 10}))
    s = make_session(demo_app(demo_url), llm, tmp_path / "a", max_steps=3)
    await s.start()
    try:
        reason = await run_exploration(s, None)
    finally:
        await s.stop()
    assert "step budget" in reason and s.action_steps == 3

    control = RunControl()
    calls = 0

    def policy(r: LLMRequest) -> Any:
        nonlocal calls
        calls += 1
        if calls == 2:
            control.cancel()
        return act({"type": "wait", "ms": 10})

    s2 = make_session(
        demo_app(demo_url), ScriptedLLM(policy=policy), tmp_path / "b", max_steps=50, control=control
    )
    await s2.start()
    try:
        reason = await run_exploration(s2, None)
    finally:
        await s2.stop()
    assert reason == "cancelled" and s2.action_steps == 2

    # cost budget
    s3 = make_session(
        demo_app(demo_url),
        ScriptedLLM(policy=lambda r: act({"type": "wait", "ms": 1}), cost_per_call=0.6),
        tmp_path / "c",
        max_steps=50,
    )
    s3.cfg.budgets.max_cost_usd = 1.0
    await s3.start()
    try:
        reason = await run_exploration(s3, None)
    finally:
        await s3.stop()
    assert "cost budget" in reason and s3.action_steps == 2


async def test_pause_resume(demo_url: str, tmp_path: Path) -> None:
    control = RunControl()
    s = make_session(
        demo_app(demo_url),
        ScriptedLLM(policy=lambda r: act({"type": "wait", "ms": 5})),
        tmp_path,
        max_steps=4,
        control=control,
    )
    await s.start()
    control.pause()
    task = asyncio.create_task(run_exploration(s, None))
    await asyncio.sleep(0.5)
    assert s.action_steps == 0 and not task.done()
    control.resume()
    reason = await asyncio.wait_for(task, 30)
    await s.stop()
    assert "step budget" in reason


async def test_destructive_guard(demo_url: str, tmp_path: Path) -> None:
    def to_profile_then_delete() -> Any:
        return scripted_login_then(
            lambda r: act({"type": "navigate", "url": "/profile.html"}),
            lambda r: act({"type": "tap", "element_id": find(r, "Delete account")}),
        )

    # ask mode: denied by a human -> rejected, still logged in on profile
    events: list[dict[str, Any]] = []
    control = RunControl()
    s = make_session(
        demo_app(demo_url),
        ScriptedLLM(policy=to_profile_then_delete()),
        tmp_path / "ask",
        events=events,
        control=control,
    )

    async def deny_when_asked() -> None:
        while not control.pending:
            await asyncio.sleep(0.05)
        rid = next(iter(control.pending))
        assert control.resolve_approval(rid, False)

    await s.start()
    denier = asyncio.create_task(deny_when_asked())
    try:
        await run_exploration(s, None)
    finally:
        await s.stop()
    await denier
    assert any(
        e["type"] == "approval_request" and "Delete account" in e["request"]["description"] for e in events
    )
    assert any("denied" in (st.error or "") for st in s.steps)

    # ask mode: approved -> action executed (account deleted -> back on login)
    control2 = RunControl()
    s2 = make_session(
        demo_app(demo_url), ScriptedLLM(policy=to_profile_then_delete()), tmp_path / "ok", control=control2
    )

    async def approve() -> None:
        while not control2.pending:
            await asyncio.sleep(0.05)
        control2.resolve_approval(next(iter(control2.pending)), True)

    await s2.start()
    approver = asyncio.create_task(approve())
    try:
        await run_exploration(s2, None)
        obs = await s2.driver.observe()
    finally:
        await s2.stop()
    await approver
    assert obs.url and obs.url.endswith("/login.html")

    # headless CI: skipped without asking; skip mode likewise; allow mode lets it through
    for mode, headless, blocked in [("ask", True, True), ("skip", False, True), ("allow", False, False)]:
        ev: list[dict[str, Any]] = []
        s3 = make_session(
            demo_app(demo_url, mode=mode),
            ScriptedLLM(policy=to_profile_then_delete()),
            tmp_path / f"{mode}{headless}",
            events=ev,
            headless_ci=headless,
        )
        await s3.start()
        try:
            await run_exploration(s3, None)
        finally:
            await s3.stop()
        assert not any(e["type"] == "approval_request" for e in ev)
        assert any("skipped by the safety guard" in (st.error or "") for st in s3.steps) is blocked


async def test_known_issues_are_suppressed(demo_url: str, tmp_path: Path) -> None:
    known = [
        {
            "title": "Uncaught JavaScript error: TypeError: Cannot read properties of undefined (reading 'length')",
            "category": "crash",
        }
    ]
    llm = ScriptedLLM(
        policy=scripted_login_then(lambda r: act({"type": "navigate", "url": "/product.html?id=2"}))
    )
    s = make_session(demo_app(demo_url), llm, tmp_path, known=known)
    await s.start()
    try:
        await run_exploration(s, None)
        await s.final_check()
    finally:
        await s.stop()
    assert not any("reading 'length'" in f.title for f in s.findings.findings)
    assert any("reading 'length'" in f.title for f in s.findings.suppressed)
    assert "Known non-issues" in llm.requests[-1].messages[0]["content"][-1]["text"]


async def test_heuristic_exploration_finds_planted_bugs(demo_url: str, tmp_path: Path) -> None:
    app = demo_app(demo_url, keywords=["delete", "deactivate"])
    s = make_session(app, HeuristicLLM(), tmp_path, max_steps=45)
    await s.start()
    try:
        await run_exploration(s, None)
        await s.final_check()
    finally:
        await s.stop()
    text = " ".join(f"{f.title} {f.description}".lower() for f in s.findings.findings)
    expected = {
        "BUG-04 console": "reading 'length'",
        "BUG-05 image": "mouse-missing",
        "BUG-02 overflow": "overflows",
        "BUG-12 label": "label",
        "BUG-14 contrast": "contrast",
        "BUG-15 terms": "terms",
    }
    missing = [k for k, v in expected.items() if v not in text]
    assert not missing, (missing, [f.title for f in s.findings.findings])
    assert len(s.app_map.screens) >= 5


async def test_llm_retry_backoff() -> None:
    import anthropic

    req = httpx.Request("POST", "https://api.anthropic.com/v1/messages")

    class Block:
        type = "tool_use"
        id = "t1"
        name = "finish"
        input = {"summary": "ok"}

    class Msg:
        content = [Block()]
        model = "claude-opus-5-5"
        stop_reason = "tool_use"

        class usage:
            input_tokens = 1000
            output_tokens = 100
            cache_read_input_tokens = 0
            cache_creation_input_tokens = 0

    calls: list[dict[str, Any]] = []
    failures = [
        anthropic.RateLimitError(
            "slow down", response=httpx.Response(429, request=req, headers={"retry-after": "0"}), body=None
        ),
        anthropic.InternalServerError("boom", response=httpx.Response(529, request=req), body=None),
    ]

    class Messages:
        async def create(self, **kw: Any) -> Any:
            calls.append(kw)
            if failures:
                raise failures.pop(0)
            return Msg()

    class Client:
        class beta:
            messages = Messages()

    sleeps: list[float] = []

    async def fake_sleep(s: float) -> None:
        sleeps.append(s)

    llm = AnthropicLLM(client=Client(), sleep=fake_sleep, base_delay=0.01)
    resp = await llm.complete(LLMRequest(system="s", messages=[{"role": "user", "content": "hi"}]))
    assert resp.tool_calls[0].name == "finish" and len(calls) == 3 and len(sleeps) == 2
    assert resp.usage.cost_usd == pytest.approx((1000 * 4 + 100 * 20) / 1e6)
    assert calls[0]["model"] == "claude-opus-5-5" and calls[0]["fallbacks"] == "default"

    class BadMessages:
        async def create(self, **kw: Any) -> Any:
            raise anthropic.BadRequestError("bad", response=httpx.Response(400, request=req), body=None)

    class BadClient:
        class beta:
            messages = BadMessages()

    with pytest.raises(LLMError, match="1 attempt"):
        await AnthropicLLM(client=BadClient(), sleep=fake_sleep).complete(LLMRequest(system="s", messages=[]))


async def test_llm_failures_abort_run(demo_url: str, tmp_path: Path) -> None:
    from qa_agent.agent.loop import RunAborted

    s = make_session(
        demo_app(demo_url), ScriptedLLM(policy=lambda r: LLMError("rate limited forever")), tmp_path
    )

    # ScriptedLLM raises exceptions returned by the policy
    await s.start()
    try:
        with pytest.raises(RunAborted, match="LLM failed 3 times"):
            await run_exploration(s, None)
    finally:
        await s.stop()
