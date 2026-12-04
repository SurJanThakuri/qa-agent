"""Android-specific oracles: crashes, ANRs, process death, missing content descriptions, slow transitions."""

from __future__ import annotations

import re

from qa_agent.drivers.android import ANR_PATTERN
from qa_agent.drivers.ui_tree import iter_elements
from qa_agent.oracles.base import Oracle, OracleContext
from qa_agent.reporting.findings import Evidence, Finding

ANDROID = {"android"}
CRASH_DIALOG = re.compile(r"(keeps stopping|has stopped|isn't responding|is not responding)", re.I)


def _excerpt(lines: list[str], idx: int, before: int = 1, after: int = 8) -> str:
    return "\n".join(lines[max(0, idx - before) : idx + after])


class CrashOracle:
    name = "android_crash"
    platforms = ANDROID

    async def check(self, ctx: OracleContext) -> list[Finding]:
        pkg = ctx.app.android.package if ctx.app.android else ""
        lines = [log.text for log in ctx.obs.logs if log.source == "logcat"]
        out: list[Finding] = []
        for i, line in enumerate(lines):
            if "FATAL EXCEPTION" in line:
                window = _excerpt(lines, i)
                if pkg and pkg not in window:
                    continue
                exc = next((m for m in lines[i + 1 : i + 6] if re.search(r"(Exception|Error)\b", m)), "")
                exc_msg = exc.split("AndroidRuntime:", 1)[-1].strip() if exc else "unknown exception"
                out.append(
                    ctx.finding(
                        self.name,
                        title=f"App crash: {exc_msg[:120]}",
                        description=f"The app process crashed (FATAL EXCEPTION) after: {ctx.last_action!r}.",
                        severity="critical",
                        category="crash",
                        confidence=0.98,
                        expected="The app keeps running.",
                        actual=exc_msg,
                        evidence=Evidence(log_excerpt=window),
                        dedupe_key=f"crash|{re.sub(r':.*', '', exc_msg)}",
                    )
                )
                break
        if not out:
            for el in iter_elements(ctx.obs.tree):
                if el.name and CRASH_DIALOG.search(el.name) and "respond" not in el.name.lower():
                    out.append(
                        ctx.finding(
                            self.name,
                            title=f"App crash dialog: {el.name}",
                            description="The system crash dialog is shown.",
                            severity="critical",
                            category="crash",
                            confidence=0.9,
                            dedupe_key="crash|dialog",
                        )
                    )
                    break
        return out


class ANROracle:
    name = "android_anr"
    platforms = ANDROID

    async def check(self, ctx: OracleContext) -> list[Finding]:
        pkg = ctx.app.android.package if ctx.app.android else ""
        for log in ctx.obs.logs:
            m = ANR_PATTERN.search(log.text)
            if m and (not pkg or m.group(1) == pkg):
                return [
                    ctx.finding(
                        self.name,
                        title=f"ANR: {pkg or m.group(1)} is not responding",
                        description="Application Not Responding — the main thread was blocked.",
                        severity="critical",
                        category="performance",
                        confidence=0.95,
                        evidence=Evidence(log_excerpt=log.text),
                        dedupe_key="anr",
                    )
                ]
        for el in iter_elements(ctx.obs.tree):
            if el.name and re.search(r"isn't responding|is not responding", el.name, re.I):
                return [
                    ctx.finding(
                        self.name,
                        title=f"ANR dialog: {el.name}",
                        severity="critical",
                        category="performance",
                        confidence=0.9,
                        dedupe_key="anr",
                    )
                ]
        return []


class ProcessDiedOracle:
    name = "android_process_died"
    platforms = ANDROID

    async def check(self, ctx: OracleContext) -> list[Finding]:
        pkg = ctx.app.android.package if ctx.app.android else ""
        state = (ctx.obs.perf or {}).get("app_state")
        died_log = next(
            (log for log in ctx.obs.logs if pkg and pkg in log.text and "has died" in log.text),
            None,
        )
        # app_state: 0 unknown, 1 not running, 2 bg suspended, 3 bg running, 4 foreground
        last_type = getattr(ctx.last_action, "type", "")
        if (state == 1 and last_type != "background_app") or died_log:
            return [
                ctx.finding(
                    self.name,
                    title=f"App process died ({pkg})",
                    description="The app is no longer running.",
                    severity="critical",
                    category="crash",
                    confidence=0.9,
                    evidence=Evidence(log_excerpt=died_log.text if died_log else f"app_state={state}"),
                    dedupe_key="process_died",
                )
            ]
        return []


class MissingContentDescriptionOracle:
    name = "android_content_desc"
    platforms = ANDROID

    async def check(self, ctx: OracleContext) -> list[Finding]:
        if not ctx.is_new_screen:
            return []
        out = []
        for el in iter_elements(ctx.obs.tree):
            if el.extra.get("missing_label"):
                rid = el.extra.get("resource_id") or el.extra.get("class_name", "").rsplit(".", 1)[-1]
                kind = "input field" if el.editable else el.role
                out.append(
                    ctx.finding(
                        self.name,
                        title=f"Missing content description on {kind} '{rid}'",
                        description=f"The {kind} '{rid}' has no contentDescription/hint, so TalkBack users "
                        "cannot tell what it is.",
                        severity="minor",
                        category="accessibility",
                        confidence=0.85,
                        wcag=["1.1.1", "4.1.2"],
                        evidence=Evidence(element={"resource_id": rid, "bounds": el.bounds.model_dump()}),
                        dedupe_key=f"a11y|contentdesc|{rid}",
                    )
                )
        return out


class SlowTransitionOracle:
    name = "android_slow_transition"
    platforms = ANDROID

    async def check(self, ctx: OracleContext) -> list[Finding]:
        limit = ctx.app.android.slow_transition_ms if ctx.app.android else 2500
        ms = (ctx.obs.perf or {}).get("transition_ms") or 0
        if ctx.last_action is None or not ctx.last_result or not ctx.last_result.navigated or ms <= limit:
            return []
        return [
            ctx.finding(
                self.name,
                title=f"Slow screen transition to {ctx.obs.activity}: {ms / 1000:.1f}s",
                severity="minor",
                category="performance",
                confidence=0.7,
                expected=f"Transition under {limit} ms",
                actual=f"{ms:.0f} ms",
                dedupe_key=f"slow|{ctx.obs.activity}",
            )
        ]


ORACLES: list[Oracle] = [
    CrashOracle(),
    ANROracle(),
    ProcessDiedOracle(),
    MissingContentDescriptionOracle(),
    SlowTransitionOracle(),
]
