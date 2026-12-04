"""Platform-independent oracles."""

from __future__ import annotations

import base64
import re
import time
from typing import Any

from qa_agent.drivers.ui_tree import actionable_elements, iter_elements
from qa_agent.oracles.base import Oracle, OracleContext
from qa_agent.reporting.findings import Evidence, Finding

ALL = {"web", "android", "ios"}


class DeadEndOracle:
    """A screen with no actionable elements and no way back (web: no links/buttons/inputs)."""

    name = "dead_end"
    platforms = ALL

    async def check(self, ctx: OracleContext) -> list[Finding]:
        if ctx.is_error_page or not ctx.is_new_screen or not ctx.obs.tree:
            return []
        if actionable_elements(ctx.obs.tree):
            return []
        if any(e.extra.get("busy") for e in iter_elements(ctx.obs.tree)):
            return []
        return [
            ctx.finding(
                self.name,
                title=f"Dead end: no navigation or actions on '{ctx.obs.title or ctx.obs.location}'",
                description="The screen has no links, buttons or inputs. A user cannot continue or go back "
                "except with the browser/system back button.",
                severity="major",
                category="ux",
                confidence=0.85,
                expected="Every screen offers a way to continue or navigate back (e.g. header, 'Continue shopping').",
                actual="No actionable elements on the screen.",
                dedupe_key=f"dead_end|{ctx.fingerprint}",
            )
        ]


class StuckLoadingOracle:
    """Spinner / progress indicator visible for longer than ``stuck_loading_seconds`` on the same screen."""

    name = "stuck_loading"
    platforms = ALL

    async def check(self, ctx: OracleContext) -> list[Finding]:
        busy = [e for e in iter_elements(ctx.obs.tree) if e.extra.get("busy")]
        st: dict[str, Any] = ctx.state.setdefault("stuck", {"visits": {}, "reported": set()})
        key = ctx.fingerprint
        now = time.time()
        same_visit = ctx.prev_obs is not None and ctx.prev_obs.fingerprint == key
        if not busy:
            st["visits"].pop(key, None)
            return []
        if not same_visit or key not in st["visits"]:
            # the driver already waited `settle_ms` (network never went idle) before this capture
            st["visits"][key] = now - (ctx.obs.settle_ms / 1000 if not ctx.obs.stable else 0)
        elapsed = now - st["visits"][key]
        if elapsed < ctx.settings.stuck_loading_seconds or key in st["reported"]:
            return []
        st["reported"].add(key)
        label = busy[0].name or busy[0].role
        return [
            ctx.finding(
                self.name,
                title=f"Loading indicator stuck for {elapsed:.0f}s: {label}",
                description=f"A loading indicator ('{label}') stayed visible for at least {elapsed:.1f}s.",
                severity="minor",
                category="performance",
                confidence=0.75,
                expected=f"Content loads within {ctx.settings.stuck_loading_seconds:.0f}s.",
                actual=f"Spinner still visible after {elapsed:.1f}s.",
                dedupe_key=f"stuck|{ctx.obs.location.split('?')[0]}|{label}",
            )
        ]


class NoOpActionOracle:
    """Tapping a button had no observable effect: same UI, no navigation, no requests, no logs."""

    name = "no_op_action"
    platforms = ALL

    async def check(self, ctx: OracleContext) -> list[Finding]:
        a, el, prev = ctx.last_action, ctx.last_action_element, ctx.prev_obs
        if a is None or el is None or prev is None or getattr(a, "type", "") != "tap":
            return []
        if el.role not in ("button",) or not el.enabled or not (ctx.last_result and ctx.last_result.ok):
            return []
        if ctx.last_result.navigated or ctx.obs.tree_hash != prev.tree_hash:
            return []
        if ctx.obs.network or ctx.obs.logs:
            return []
        if (el.extra.get("input_type") or "") == "submit":
            return []  # validation-less submits are covered by other oracles
        return [
            ctx.finding(
                self.name,
                title=f"Button '{el.name}' does nothing",
                description=f"Tapping the button '{el.name}' produced no visible change, no navigation and no "
                "network activity.",
                severity="minor",
                category="functional",
                confidence=0.6,
                expected="Pressing a button gives feedback or performs an action.",
                actual="Nothing happened.",
                evidence=Evidence(
                    element={"label": el.name, "role": el.role, "bounds": el.bounds.model_dump()}
                ),
                dedupe_key=f"noop|{ctx.obs.location.split('?')[0]}|{el.name.lower()}",
            )
        ]


_ERR_TEXT = [
    (re.compile(r"\bundefined\b"), "undefined"),
    (re.compile(r"\bNaN\b"), "NaN"),
    (re.compile(r"\[object Object\]"), "[object Object]"),
    (re.compile(r"\bnull\b"), "null"),
    (re.compile(r"Traceback \(most recent call last\)|Exception in thread|stack trace", re.I), "stack trace"),
    (re.compile(r"\b(Error|Status) 5\d\d\b|Internal Server Error", re.I), "server error text"),
]
_NEG_MONEY = re.compile(r"(-\s?[$€£]\s?\d|[$€£]\s?-\d|\(\s?[$€£]\d)")


class ContentErrorOracle:
    """Visible programmer-error text (undefined / NaN / [object Object] / stack traces) or negative money."""

    name = "content_errors"
    platforms = ALL

    async def check(self, ctx: OracleContext) -> list[Finding]:
        out: list[Finding] = []
        for el in iter_elements(ctx.obs.tree):
            if el.editable:
                continue
            text = " ".join(filter(None, [el.label, el.text]))
            if not text:
                continue
            for pat, what in _ERR_TEXT:
                if pat.search(text):
                    out.append(
                        ctx.finding(
                            self.name,
                            title=f"Raw '{what}' shown to the user: \"{text[:60]}\"",
                            description=f"The UI displays developer-facing text ('{what}'): \"{text[:200]}\".",
                            severity="minor" if what in ("null", "NaN") else "major",
                            category="content",
                            confidence=0.7,
                            expected="User-friendly message.",
                            actual=text[:200],
                            evidence=Evidence(element={"label": el.name, "role": el.role}),
                            dedupe_key=f"errtext|{ctx.obs.location.split('?')[0]}|{what}",
                        )
                    )
                    break
            if _NEG_MONEY.search(text):
                out.append(
                    ctx.finding(
                        self.name,
                        title=f'Negative amount displayed: "{text[:50]}"',
                        description=f"A negative monetary value is shown ('{text[:100]}'). This usually means "
                        "invalid input (e.g. a negative quantity) was accepted.",
                        severity="major",
                        category="functional",
                        confidence=0.75,
                        expected="Quantities/prices cannot become negative; invalid input is rejected.",
                        actual=text[:200],
                        evidence=Evidence(element={"label": el.name, "role": el.role}),
                        dedupe_key=f"negmoney|{ctx.obs.location.split('?')[0]}",
                    )
                )
        return out


class VisualAnomalyOracle:
    """LLM-vision check for overlap, truncation, broken images and contrast — new screens only (cost control)."""

    name = "visual_llm"
    platforms = ALL

    async def check(self, ctx: OracleContext) -> list[Finding]:
        if not ctx.is_new_screen or ctx.llm is None or not ctx.obs.screenshot:
            return []
        if not getattr(ctx.llm, "supports_vision", False):
            return []
        from qa_agent.agent.llm import LLMRequest
        from qa_agent.agent.prompts import load_prompt

        req = LLMRequest(
            system=load_prompt("visual_judge"),
            messages=[
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "image",
                            "source": {
                                "type": "base64",
                                "media_type": "image/png",
                                "data": base64.standard_b64encode(ctx.obs.screenshot).decode(),
                            },
                        },
                        {"type": "text", "text": f"Screen: {ctx.obs.title or ''} {ctx.obs.location}"},
                    ],
                }
            ],
            tools=[VISUAL_TOOL],
            max_tokens=2000,
            purpose="visual",
        )
        resp = await ctx.llm.complete(req)
        ctx.state.setdefault("extra_usage", []).append(resp.usage)
        out: list[Finding] = []
        for call in resp.tool_calls:
            if call.name != "report_visual_issues":
                continue
            for issue in call.input.get("issues", [])[:5]:
                conf = float(issue.get("confidence", 0.5))
                if conf < 0.35:
                    continue
                out.append(
                    ctx.finding(
                        self.name,
                        title=str(issue.get("title", "Visual issue"))[:120],
                        description=str(issue.get("description", "")),
                        severity=issue.get("severity", "minor")
                        if issue.get("severity") in ("critical", "major", "minor", "trivial")
                        else "minor",
                        category="accessibility" if issue.get("kind") == "contrast" else "visual",
                        confidence=conf,
                        source="llm-judgment",
                        expected="Clean layout: no overlap, truncation, broken images or low-contrast text.",
                        actual=str(issue.get("description", ""))[:300],
                    )
                )
        return out


VISUAL_TOOL = {
    "name": "report_visual_issues",
    "description": "Report visual defects found in the screenshot. Report an empty list if there are none.",
    "input_schema": {
        "type": "object",
        "properties": {
            "issues": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "title": {"type": "string"},
                        "description": {"type": "string"},
                        "kind": {
                            "type": "string",
                            "enum": [
                                "overlap",
                                "truncation",
                                "overflow",
                                "broken_image",
                                "contrast",
                                "layout",
                                "other",
                            ],
                        },
                        "severity": {"type": "string", "enum": ["critical", "major", "minor", "trivial"]},
                        "confidence": {"type": "number"},
                    },
                    "required": ["title", "description", "kind", "severity", "confidence"],
                },
            }
        },
        "required": ["issues"],
    },
}

ORACLES: list[Oracle] = [DeadEndOracle(), StuckLoadingOracle(), NoOpActionOracle(), ContentErrorOracle()]
