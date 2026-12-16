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


# ---------------------------------------------------------------- OpenRouter / OpenAI-compatible


def _to_openai_messages(system: str, messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = [{"role": "system", "content": system}]
    for msg in messages:
        role = msg.get("role", "user")
        content = msg.get("content")
        if isinstance(content, str):
            out.append({"role": role, "content": content})
            continue
        parts: list[dict[str, Any]] = []
        for block in content or []:
            btype = block.get("type")
            if btype == "text":
                parts.append({"type": "text", "text": block.get("text", "")})
            elif btype == "image":
                src = block.get("source") or {}
                data = src.get("data", "")
                media = src.get("media_type", "image/png")
                if data:
                    parts.append({"type": "image_url", "image_url": {"url": f"data:{media};base64,{data}"}})
            elif btype == "image_url":
                parts.append(block)
        out.append({"role": role, "content": parts or ""})
    return out


def _to_openai_tools(tools: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out = []
    for t in tools:
        if t.get("type") == "function" and "function" in t:
            out.append(t)
            continue
        out.append(
            {
                "type": "function",
                "function": {
                    "name": t["name"],
                    "description": t.get("description", ""),
                    "parameters": t.get("input_schema") or {"type": "object", "properties": {}},
                },
            }
        )
    return out


class OpenRouterLLM:
    """OpenAI-compatible chat completions (OpenRouter). Works with free :free models."""

    name = "openrouter"
    supports_vision = False  # set per-model by caller; many free models are text-only

    def __init__(
        self,
        model: str,
        api_key: str,
        base_url: str = "https://openrouter.ai/api/v1",
        max_retries: int = 4,
        base_delay: float = 1.5,
        supports_vision: bool = False,
        client: Any = None,
        sleep: Callable[[float], Any] = asyncio.sleep,
    ) -> None:
        self.model = model
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.max_retries = max_retries
        self.base_delay = base_delay
        self.supports_vision = supports_vision
        self._client = client
        self._sleep = sleep

    async def complete(self, req: LLMRequest) -> LLMResponse:
        import httpx

        payload: dict[str, Any] = {
            "model": self.model,
            "messages": _to_openai_messages(req.system, req.messages),
            "max_tokens": req.max_tokens,
            "temperature": 0.2,
        }
        if req.tools:
            payload["tools"] = _to_openai_tools(req.tools)
            payload["tool_choice"] = "auto"
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
            # OpenRouter recommends these; harmless elsewhere.
            "HTTP-Referer": "https://github.com/SurJanThakuri/qa-agent",
            "X-Title": "QA Agent",
        }

        owns = self._client is None
        client = self._client or httpx.AsyncClient(timeout=120)
        attempt = 0
        try:
            while True:
                try:
                    r = await client.post(f"{self.base_url}/chat/completions", json=payload, headers=headers)
                    if r.status_code >= 400:
                        # retry transient errors / rate limits
                        retryable = r.status_code in (408, 409, 429) or r.status_code >= 500
                        body = r.text[:500]
                        if not retryable or attempt >= self.max_retries:
                            raise LLMError(f"OpenRouter error {r.status_code}: {body}")
                        delay = self._retry_delay(attempt, r.headers.get("retry-after"))
                        log.warning(
                            "OpenRouter %s, retry %d in %.1fs: %s",
                            r.status_code,
                            attempt + 1,
                            delay,
                            body[:200],
                        )
                        await self._sleep(delay)
                        attempt += 1
                        continue
                    data = r.json()
                    break
                except httpx.HTTPError as e:
                    if attempt >= self.max_retries:
                        raise LLMError(f"OpenRouter call failed after {attempt + 1} attempt(s): {e}") from e
                    delay = self._retry_delay(attempt, None)
                    log.warning(
                        "OpenRouter request failed (%s), retry %d in %.1fs",
                        type(e).__name__,
                        attempt + 1,
                        delay,
                    )
                    await self._sleep(delay)
                    attempt += 1
        finally:
            if owns:
                await client.aclose()

        return self._parse(data)

    def _retry_delay(self, attempt: int, retry_after: str | None) -> float:
        delay = min(self.base_delay * (2**attempt) + random.uniform(0, 0.5), 60)
        if retry_after:
            try:
                delay = max(delay, float(retry_after))
            except ValueError:
                pass
        return delay

    def _parse(self, data: dict[str, Any]) -> LLMResponse:
        choices = data.get("choices") or []
        msg = (choices[0].get("message") if choices else None) or {}
        calls: list[ToolCall] = []
        for i, tc in enumerate(msg.get("tool_calls") or []):
            fn = tc.get("function") or {}
            name = fn.get("name") or tc.get("name") or ""
            raw = fn.get("arguments", "{}")
            if isinstance(raw, str):
                try:
                    inp = json.loads(raw)
                except json.JSONDecodeError:
                    inp = {}
            else:
                inp = raw or {}
            if not isinstance(inp, dict):
                inp = {}
            calls.append(ToolCall(id=str(tc.get("id") or f"t{i}"), name=name, input=inp))

        text = msg.get("content") or ""
        if isinstance(text, list):  # some providers return content parts
            text = "\n".join(p.get("text", "") for p in text if isinstance(p, dict))
        usage_raw = data.get("usage") or {}
        usage = Usage(
            input_tokens=int(usage_raw.get("prompt_tokens") or 0),
            output_tokens=int(usage_raw.get("completion_tokens") or 0),
            cost_usd=0.0,
        )
        model = str(data.get("model") or self.model)
        finish = (choices[0].get("finish_reason") if choices else None) or None
        return LLMResponse(tool_calls=calls, text=str(text), usage=usage, model=model, stop_reason=finish)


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
    if kind == "openrouter":
        if not s.openrouter_key_present:
            raise LLMError(
                "No OpenRouter API key. Add one in the dashboard (Settings -> OpenRouter), or set "
                "OPENROUTER_API_KEY in the environment. Free models: https://openrouter.ai/models?max_price=0"
            )
        chosen = model or s.openrouter_model
        # Heuristic: vision-capable if model name hints at it; user can still use text-only (UI tree fallback).
        vision = any(
            x in chosen.lower()
            for x in ("vision", "vl", "gemma-3", "llama-3.2-11b-vision", "pixtral", "gpt-4o")
        )
        return OpenRouterLLM(
            model=chosen,
            api_key=s.effective_openrouter_key,
            base_url=s.openrouter_base_url,
            supports_vision=vision,
        )
    if kind in ("heuristic", "mock"):
        from qa_agent.agent.heuristic import HeuristicLLM

        return HeuristicLLM()
    raise LLMError(f"unknown LLM kind {kind}")
