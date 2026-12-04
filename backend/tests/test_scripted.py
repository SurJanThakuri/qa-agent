"""Scripted mode: YAML schema, selection, runner, per-step results and hybrid explore_after."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from helpers import act, demo_app, find, make_session

from qa_agent.agent.heuristic import HeuristicLLM
from qa_agent.agent.llm import LLMRequest, ScriptedLLM
from qa_agent.agent.scripted import (
    TestCase,
    TestCaseError,
    dump_test_case,
    load_suites,
    load_test_cases,
    parse_test_case,
    run_test_case,
    select_cases,
    suite_cases,
)

REPO = Path(__file__).resolve().parents[2]
DEMO_CASES = REPO / "test_cases" / "demo"


def test_parse_valid_and_roundtrip() -> None:
    tc = parse_test_case(
        """
id: TC-012
title: Apply coupon at checkout
platforms: [web, android]
tags: [Checkout, smoke]
preconditions: Logged in as test_user, cart has 1 item
steps:
  - Open the cart
  - Enter coupon "SAVE10" and apply
expect:
  - Total is reduced by 10%
  - A success message is shown
explore_after: 15
"""
    )
    assert tc.tags == ["checkout", "smoke"] and tc.explore_after == 15
    assert [i["kind"] for i in tc.checklist()] == ["step", "step", "expect", "expect"]
    assert parse_test_case(dump_test_case(tc)) == tc


@pytest.mark.parametrize(
    "text,msg",
    [
        ("id: [unclosed", "invalid YAML"),
        ("- just a list", "mapping"),
        ("id: X\ntitle: T\nsteps: []", "steps"),
        ("id: X\ntitle: T\nsteps: [ok]\nplatforms: [windows]", "platforms"),
        ("id: X\ntitle: T\nsteps: [ok]\nbogus: 1", "bogus"),
        ("id: X\ntitle: ''\nsteps: [ok]", "title"),
        ("id: X\ntitle: T\nsteps: ['  ']", "non-empty"),
        ("id: X\ntitle: T\nsteps: [a]\nexplore_after: -3", "explore_after"),
    ],
)
def test_parse_errors(text: str, msg: str) -> None:
    with pytest.raises(TestCaseError, match=msg):
        parse_test_case(text)


def test_demo_cases_and_suites_load() -> None:
    cases = [tc for _, tc in load_test_cases(DEMO_CASES)]
    ids = {c.id for c in cases}
    assert {"TC-001", "TC-012", "TC-013", "TC-020", "TC-030"} <= ids
    assert {c.id for c in select_cases(cases, tags=["smoke"])} == {"TC-001", "TC-012"}
    assert {c.id for c in select_cases(cases, platform="android")} == {"TC-030"}
    suites = {s.name: s for s in load_suites(DEMO_CASES)}
    assert {c.id for c in suite_cases(suites["checkout"], cases)} == {"TC-012", "TC-013", "TC-020"}
    assert len(suite_cases(suites["full-demo"], cases)) == 5


@pytest.fixture
def creds(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("QA_DEMO_USER", "test@shop.dev")
    monkeypatch.setenv("QA_DEMO_PASSWORD", "password123")


def _case(case_id: str) -> TestCase:
    return next(tc for _, tc in load_test_cases(DEMO_CASES) if tc.id == case_id)


@pytest.mark.browser
async def test_scripted_runs_with_heuristic_llm(demo_url: str, tmp_path: Path, creds: None) -> None:
    events: list[dict[str, Any]] = []
    s = make_session(demo_app(demo_url), HeuristicLLM(), tmp_path, max_steps=80, events=events)
    await s.start()
    try:
        ok = await run_test_case(s, _case("TC-001"))
        coupon = await run_test_case(s, _case("TC-012"))  # explore_after: 6 -> hybrid
        qty = await run_test_case(s, _case("TC-020"))
        welcome = await run_test_case(s, _case("TC-013"))
    finally:
        await s.stop()
    assert ok.status == "passed", ok.items
    assert all(i.screenshot and (tmp_path / i.screenshot).exists() for i in ok.items)
    assert coupon.status == "passed", coupon.items
    assert coupon.explore_steps > 0 and any(st.phase == "hybrid" for st in s.steps)
    # BUG-08: total not updated -> second expectation fails
    assert qty.status == "failed"
    assert [i.status for i in qty.items][-2:] == ["passed", "failed"]
    assert "$38.00" in qty.items[-1].evidence
    # BUG-09: WELCOME coupon -> 500 -> expectation fails + server-error finding
    assert welcome.status == "failed"
    assert any("/api/coupon" in f.title for f in s.findings.findings)
    assert sum(1 for e in events if e["type"] == "case_result") == 4
    assert all(st.test_case_id for st in s.steps if st.phase == "scripted" and not st.is_reset)


@pytest.mark.browser
async def test_scripted_with_mock_llm_marks_and_blocks(demo_url: str, tmp_path: Path, creds: None) -> None:
    tc = TestCase(id="TC-X", title="t", steps=["Click the Missing button", "Something else"], expect=["Done"])

    def policy(req: LLMRequest) -> Any:
        cur = req.context["current_item"]
        if cur == 1:
            return {
                "tool": "mark_step_result",
                "input": {"step_index": 1, "status": "failed", "evidence": "no such button"},
            }
        return {"tool": "finish", "input": {"summary": "x"}}

    s = make_session(demo_app(demo_url), ScriptedLLM(policy=policy), tmp_path)
    await s.start()
    try:
        res = await run_test_case(s, tc)
    finally:
        await s.stop()
    assert res.status == "failed"
    assert [i.status for i in res.items] == ["failed", "blocked", "blocked"]

    # wrong index is rejected with feedback; actions are attributed to the current item
    calls = iter(
        [
            {"tool": "mark_step_result", "input": {"step_index": 2, "status": "passed", "evidence": "?"}},
            lambda r: [act({"type": "type", "element_id": find(r, "Email", True), "text": "a@b.c"})],
            {"tool": "mark_step_result", "input": {"step_index": 1, "status": "passed", "evidence": "typed"}},
            {"tool": "mark_step_result", "input": {"step_index": 2, "status": "passed", "evidence": "ok"}},
            {"tool": "mark_step_result", "input": {"step_index": 3, "status": "passed", "evidence": "ok"}},
        ]
    )

    def policy2(req: LLMRequest) -> Any:
        nxt = next(calls)
        return nxt(req) if callable(nxt) else nxt

    llm = ScriptedLLM(policy=policy2)
    s2 = make_session(demo_app(demo_url), llm, tmp_path / "2")
    await s2.start()
    try:
        res2 = await run_test_case(s2, tc)
    finally:
        await s2.stop()
    assert res2.status == "passed"
    assert any("Work on item 1 first" in fb for fb in llm.requests[1].context["feedback"])
    assert res2.items[0].agent_steps
