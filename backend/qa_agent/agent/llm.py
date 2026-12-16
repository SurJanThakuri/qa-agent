"""LLM abstraction. Every model call goes through ``LLMClient.complete`` so it can be mocked and swapped.

Implementations:
- ``AnthropicLLM``: Claude via the Anthropic SDK (tool use + vision), retry with exponential backoff.
- ``ScriptedLLM``: deterministic test double returning queued responses or calling a policy function.
- ``HeuristicLLM``: offline, rule-based coverage-guided explorer speaking the same tool protocol
  (see ``agent/heuristic.py``). Used without an API key and in end-to-end tests.
"""

from __future__ import annotations

import asyncio
import json
import logging
import random
from collections.abc import Callable
from typing import Any, Protocol

from pydantic import BaseModel, Field

log = logging.getLogger(__name__)

# $ per million tokens (input, output). Cache reads 0.1x input, cache writes 1.25x input.
PRICING: dict[str, tuple[float, float]] = {
    "claude-fable-5-2": (8.0, 40.0),
    "claude-opus-5-5": (4.0, 20.0),
    "claude-opus-5": (5.0, 25.0),
    "claude-opus-4-8": (5.0, 25.0),
    "claude-sonnet-5-5": (2.0, 10.0),
    "claude-sonnet-5": (2.0, 10.0),
    "claude-sonnet-4-6": (3.0, 15.0),
    "claude-haiku-5-5": (0.10, 0.50),
    "claude-haiku-4-5": (1.0, 5.0),
}


class Usage(BaseModel):
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0
    cost_usd: float = 0.0

    def __add__(self, other: Usage) -> Usage:
        return Usage(
            input_tokens=self.input_tokens + other.input_tokens,
            output_tokens=self.output_tokens + other.output_tokens,
            cache_read_tokens=self.cache_read_tokens + other.cache_read_tokens,
            cache_write_tokens=self.cache_write_tokens + other.cache_write_tokens,
            cost_usd=self.cost_usd + other.cost_usd,
        )


def estimate_cost(model: str, u: Usage) -> float:
    price_in, price_out = PRICING.get(model, (4.0, 20.0))
    return (
        u.input_tokens * price_in
        + u.cache_read_tokens * price_in * 0.1
        + u.cache_write_tokens * price_in * 1.25
        + u.output_tokens * price_out
    ) / 1_000_000


class ToolCall(BaseModel):
    id: str = ""
    name: str
    input: dict[str, Any] = Field(default_factory=dict)


class LLMRequest(BaseModel):
    system: str
    messages: list[dict[str, Any]]
    tools: list[dict[str, Any]] = Field(default_factory=list)
    max_tokens: int = 4000
    purpose: str = "decide"  # decide | visual | check
    # Structured view of the same state, for non-LLM policies (HeuristicLLM). Ignored by real models.
    context: dict[str, Any] = Field(default_factory=dict)


class LLMResponse(BaseModel):
    tool_calls: list[ToolCall] = Field(default_factory=list)
    text: str = ""
    usage: Usage = Field(default_factory=Usage)
    model: str = ""
    stop_reason: str | None = None


class LLMError(RuntimeError):
    pass


class LLMClient(Protocol):
    name: str
    model: str
    supports_vision: bool

    async def complete(self, req: LLMRequest) -> LLMResponse: ...


# ---------------------------------------------------------------- Anthropic


class AnthropicLLM:
    name = "anthropic"
    supports_vision = True

    def __init__(
        self,
        model: str = "claude-opus-5-5",
        effort: str = "low",
        max_retries: int = 5,
        base_delay: float = 1.0,
        client: Any = None,
        api_key: str | None = None,
        sleep: Callable[[float], Any] = asyncio.sleep,
    ) -> None:
        self.model = model
        self.effort = effort
        self.max_retries = max_retries
        self.base_delay = base_delay
        self._sleep = sleep
        if client is None:
            import anthropic

            # we do our own retry/backoff so it is visible in run logs and testable
            kwargs: dict[str, Any] = {"max_retries": 0, "timeout": 120}
            if api_key:
                kwargs["api_key"] = api_key
            client = anthropic.AsyncAnthropic(**kwargs)
        self._client = client

    async def complete(self, req: LLMRequest) -> LLMResponse:
        import anthropic

        kwargs: dict[str, Any] = {
            "model": self.model,
            "max_tokens": req.max_tokens,
            "system": [{"type": "text", "text": req.system, "cache_control": {"type": "ephemeral"}}],
            "messages": req.messages,
            "output_config": {"effort": self.effort},
            "betas": ["server-side-fallback-2026-07-01"],
            "fallbacks": "default",
        }
        if req.tools:
            kwargs["tools"] = req.tools
            kwargs["tool_choice"] = {"type": "auto"}
        attempt = 0
        while True:
            try:
                msg = await self._client.beta.messages.create(**kwargs)
                break
            except (
                anthropic.RateLimitError,
                anthropic.InternalServerError,
                anthropic.APIConnectionError,
            ) as e:
                retryable = True
                err: Exception = e
            except anthropic.APIStatusError as e:
                retryable = e.status_code >= 500 or e.status_code in (408, 409, 429)
                err = e
            if not retryable or attempt >= self.max_retries:
                raise LLMError(f"LLM call failed after {attempt + 1} attempt(s): {err}") from err
            delay = min(self.base_delay * (2**attempt) + random.uniform(0, 0.5), 60)
            retry_after = getattr(getattr(err, "response", None), "headers", {}).get("retry-after")
            if retry_after:
                try:
                    delay = max(delay, float(retry_after))
                except ValueError:
                    pass
            log.warning("LLM call failed (%s), retry %d in %.1fs", type(err).__name__, attempt + 1, delay)
            await self._sleep(delay)
            attempt += 1
        return self._parse(msg)

    def _parse(self, msg: Any) -> LLMResponse:
        calls: list[ToolCall] = []
        texts: list[str] = []
        for block in msg.content:
            btype = getattr(block, "type", "")
            if btype == "tool_use":
                inp = block.input
                if isinstance(inp, str):
                    try:
                        inp = json.loads(inp)
                    except json.JSONDecodeError:
                        inp = {}
                calls.append(ToolCall(id=block.id, name=block.name, input=dict(inp or {})))
            elif btype == "text":
                texts.append(block.text)
        u = msg.usage
        usage = Usage(
            input_tokens=getattr(u, "input_tokens", 0) or 0,
            output_tokens=getattr(u, "output_tokens", 0) or 0,
            cache_read_tokens=getattr(u, "cache_read_input_tokens", 0) or 0,
            cache_write_tokens=getattr(u, "cache_creation_input_tokens", 0) or 0,
        )
        usage.cost_usd = estimate_cost(self.model, usage)
        if msg.stop_reason == "refusal":
            texts.append("[model declined this request]")
        return LLMResponse(
            tool_calls=calls, text="\n".join(texts), usage=usage, model=msg.model, stop_reason=msg.stop_reason
        )


# ---------------------------------------------------------------- test doubles


class ScriptedLLM:
    """Returns queued responses in order, or delegates to ``policy(request) -> LLMResponse``.

    Responses may be given as dicts: ``{"tool": "perform_action", "input": {...}}`` or lists of such.
    """

    name = "mock"
    model = "mock"
    supports_vision = False

    def __init__(
        self,
        responses: list[Any] | None = None,
        policy: Callable[[LLMRequest], LLMResponse | dict[str, Any] | list[Any]] | None = None,
        cost_per_call: float = 0.0,
    ) -> None:
        self.responses = list(responses or [])
        self.policy = policy
        self.requests: list[LLMRequest] = []
        self.cost_per_call = cost_per_call

    async def complete(self, req: LLMRequest) -> LLMResponse:
        self.requests.append(req)
        if self.policy is not None:
            raw: Any = self.policy(req)
        elif self.responses:
            raw = self.responses.pop(0)
        else:
            raw = {"tool": "finish", "input": {"summary": "script exhausted"}}
        if isinstance(raw, Exception):
            raise raw
        resp = raw if isinstance(raw, LLMResponse) else to_response(raw)
        resp.usage = resp.usage + Usage(input_tokens=1000, output_tokens=100, cost_usd=self.cost_per_call)
        return resp


def to_response(raw: dict[str, Any] | list[Any]) -> LLMResponse:
    items = raw if isinstance(raw, list) else [raw]
    calls = [ToolCall(id=f"t{i}", name=it["tool"], input=it.get("input", {})) for i, it in enumerate(items)]
    return LLMResponse(tool_calls=calls, model="mock")


def create_llm(kind: str | None = None, model: str | None = None, effort: str | None = None) -> LLMClient:
    from qa_agent.config import get_settings

    s = get_settings()
    kind = kind or s.effective_llm
    if kind == "anthropic":
        if not s.anthropic_key_present:
            raise LLMError(
                "No Anthropic API key. Add one in the dashboard (Settings -> AI model key), or set "
                "ANTHROPIC_API_KEY in the environment, or use the offline heuristic mode "
                "(QA_AGENT_LLM=heuristic / --llm heuristic)."
            )
        return AnthropicLLM(
            model=model or s.model,
            effort=effort or s.effort,
            api_key=s.anthropic_api_key.strip() or None,
        )
    if kind in ("heuristic", "mock"):
        from qa_agent.agent.heuristic import HeuristicLLM

        return HeuristicLLM()
    raise LLMError(f"unknown LLM kind {kind}")
