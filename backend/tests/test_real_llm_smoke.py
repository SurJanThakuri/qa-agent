"""Real-LLM smoke test: runs only when ANTHROPIC_API_KEY is set (costs a few cents)."""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from helpers import demo_app, make_session

from qa_agent.agent.explorer import run_exploration
from qa_agent.agent.llm import AnthropicLLM

pytestmark = [
    pytest.mark.llm,
    pytest.mark.browser,
    pytest.mark.skipif(not os.environ.get("ANTHROPIC_API_KEY"), reason="ANTHROPIC_API_KEY not set"),
]


async def test_real_llm_explores_a_few_steps(
    demo_url: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("QA_DEMO_USER", "test@shop.dev")
    monkeypatch.setenv("QA_DEMO_PASSWORD", "password123")
    llm = AnthropicLLM(model=os.environ.get("QA_AGENT_MODEL", "claude-opus-5-5"), effort="low")
    s = make_session(demo_app(demo_url), llm, tmp_path, max_steps=6)
    await s.start()
    try:
        await run_exploration(s, "Log in and look at a product page.")
    finally:
        await s.stop()
    assert s.action_steps >= 3
    assert s.usage.input_tokens > 0 and s.usage.cost_usd > 0
    assert any(st.action for st in s.steps)
