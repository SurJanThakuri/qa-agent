"""Web-specific oracles: console, network, axe-core accessibility, performance, broken links/images, overflow."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any
from urllib.parse import urljoin, urlparse

from qa_agent.drivers.ui_tree import iter_elements
from qa_agent.oracles.base import Oracle, OracleContext
from qa_agent.reporting.findings import Evidence, Finding
from qa_agent.safety import host_allowed

WEB = {"web"}
AXE_PATH = Path(__file__).parent / "vendor" / "axe.min.js"
_LINECOL = re.compile(r":\d+(:\d+)?")


def _path(url: str) -> str:
    u = urlparse(url)
    return u.path or "/"


class ConsoleErrorOracle:
    name = "console_errors"
    platforms = WEB

    async def check(self, ctx: OracleContext) -> list[Finding]:
        out: list[Finding] = []
        for log in ctx.obs.logs:
            if log.level not in ("error", "fatal") or log.source not in ("console", "pageerror"):
                continue
            if log.text.startswith("Failed to load resource"):
                continue  # covered by the network oracle
            uncaught = log.source == "pageerror" or "Uncaught" in log.text
            msg = log.text.strip().splitlines()[0][:160]
            out.append(
                ctx.finding(
                    self.name,
                    title=("Uncaught JavaScript error: " if uncaught else "Console error: ") + msg,
                    description=f"The browser reported a JavaScript {'exception' if uncaught else 'error'} on "
                    f"{_path(ctx.obs.url or '')}: {log.text[:500]}",
                    severity="major" if uncaught else "minor",
                    category="crash" if uncaught else "functional",
                    confidence=0.95,
                    expected="No JavaScript errors.",
                    actual=msg,
                    evidence=Evidence(
                        log_excerpt=log.text[:2000] + (f"\n  at {log.location}" if log.location else "")
                    ),
                    dedupe_key=f"console|{_LINECOL.sub('', msg.lower())}",
                )
            )
        return out


class NetworkErrorOracle:
    """5xx on any request; 4xx/failures on documents and static resources (images, scripts, styles)."""

    name = "network_errors"
    platforms = WEB
    RESOURCE_TYPES = {"document", "image", "script", "stylesheet", "font", "media"}

    async def check(self, ctx: OracleContext) -> list[Finding]:
        out: list[Finding] = []
        for n in ctx.obs.network:
            rtype = n.resource_type or ""
            if n.failure:
                if (
                    "ERR_ABORTED" in n.failure
                    or "BLOCKED_BY_CLIENT" in n.failure
                    or rtype not in self.RESOURCE_TYPES
                ):
                    continue
                status_txt = n.failure
            elif n.status and (n.status >= 500 or (n.status >= 400 and rtype in self.RESOURCE_TYPES)):
                status_txt = str(n.status)
            else:
                continue
            path = _path(n.url)
            is_image = rtype == "image"
            server = n.status is not None and n.status >= 500
            if is_image:
                title = f"Broken image: {path} ({status_txt})"
                sev, cat = "minor", "visual"
            elif rtype == "document":
                title = f"Page request failed: {n.method} {path} → {status_txt}"
                sev, cat = ("critical" if server else "major"), "network"
            else:
                title = f"Server error: {n.method} {path} → {status_txt}"
                sev, cat = ("major" if server else "minor"), "network"
            out.append(
                ctx.finding(
                    self.name,
                    title=title,
                    description=f"{n.method} {n.url} returned {status_txt}"
                    + (f" after {n.duration_ms:.0f} ms." if n.duration_ms else "."),
                    severity=sev,
                    category=cat,
                    confidence=0.95,
                    expected="Request succeeds (2xx/3xx)." if not server else "No server errors.",
                    actual=f"{n.method} {path} → {status_txt}",
                    evidence=Evidence(request=f"{n.method} {n.url} -> {status_txt}"),
                    dedupe_key=f"net|{n.method}|{path}|{status_txt}",
                )
            )
        return out


class BrokenImageOracle:
    name = "broken_images"
    platforms = WEB

    async def check(self, ctx: OracleContext) -> list[Finding]:
        out = []
        for el in iter_elements(ctx.obs.tree):
            if el.role == "image" and el.extra.get("img_broken"):
                src = str(el.extra.get("src") or "")
                out.append(
                    ctx.finding(
                        self.name,
                        title=f"Broken image: {_path(src) if src else el.name}",
                        description=f"Image '{el.name or src}' failed to render (naturalWidth = 0).",
                        severity="minor",
                        category="visual",
                        confidence=0.9,
                        expected="Image renders.",
                        actual="Broken image placeholder.",
                        evidence=Evidence(
                            element={"label": el.name, "src": src, "bounds": el.bounds.model_dump()}
                        ),
                        dedupe_key=f"net|GET|{_path(src)}|404" if src else None,
                    )
                )
        return out


class TextOverflowOracle:
    name = "text_overflow"
    platforms = WEB

    async def check(self, ctx: OracleContext) -> list[Finding]:
        if ctx.is_error_page or not ctx.is_new_screen:
            return []
        out = []
        for el in iter_elements(ctx.obs.tree):
            if el.extra.get("overflow") and el.name:
                out.append(
                    ctx.finding(
                        self.name,
                        title=f'Text overflows its container: "{el.name[:50]}"',
                        description=f'The text "{el.name[:200]}" is wider than its container and spills '
                        "outside of it (no wrapping or truncation).",
                        severity="minor",
                        category="visual",
                        confidence=0.8,
                        expected="Long text wraps or is truncated with an ellipsis.",
                        actual="Text overflows the container.",
                        evidence=Evidence(element={"label": el.name, "bounds": el.bounds.model_dump()}),
                        dedupe_key=f"overflow|{el.name[:40].lower()}",
                    )
                )
        return out[:5]


_IMPACT = {"critical": "major", "serious": "major", "moderate": "minor", "minor": "trivial"}
_WCAG_TAG = re.compile(r"^wcag(\d)(\d)(\d+)$")


def wcag_from_tags(tags: list[str]) -> list[str]:
    out = []
    for t in tags:
        m = _WCAG_TAG.match(t)
        if m:
            out.append(".".join(m.groups()))
    return out


class AxeAccessibilityOracle:
    """Runs axe-core once per new screen. Falls back to built-in label checks if axe can't be injected."""

    name = "axe"
    platforms = WEB

    async def check(self, ctx: OracleContext) -> list[Finding]:
        if (
            ctx.is_error_page
            or not ctx.is_new_screen
            or ctx.driver is None
            or not hasattr(ctx.driver, "evaluate")
        ):
            return []
        try:
            results = await self._run_axe(ctx)
        except Exception as e:
            ctx.state.setdefault("oracle_errors", []).append(f"axe: {e}")
            return self._fallback(ctx)
        out: list[Finding] = []
        for v in results:
            nodes = v.get("nodes", [])
            targets = [" ".join(map(str, n.get("target", []))) for n in nodes[:5]]
            wcag = wcag_from_tags(v.get("tags", []))
            summary = (nodes[0].get("failureSummary") or "").strip() if nodes else ""
            out.append(
                ctx.finding(
                    self.name,
                    title=f"Accessibility: {v.get('help', v.get('id'))}",
                    description=f"{v.get('description', '')} Affected: {', '.join(targets)}"
                    + (f" (+{len(nodes) - 5} more)" if len(nodes) > 5 else "")
                    + (f"\n{summary}" if summary else ""),
                    severity=_IMPACT.get(v.get("impact") or "moderate", "minor"),  # type: ignore[arg-type]
                    category="accessibility",
                    confidence=0.9,
                    expected="WCAG " + ", ".join(wcag) if wcag else "No accessibility violations.",
                    actual=summary[:300] or v.get("help", ""),
                    wcag=wcag,
                    evidence=Evidence(
                        extra={"rule": v.get("id"), "help_url": v.get("helpUrl"), "targets": targets},
                        element={"targets": targets},
                    ),
                    dedupe_key=f"axe|{v.get('id')}|{targets[0] if targets else ''}",
                )
            )
        return out

    async def _run_axe(self, ctx: OracleContext) -> list[dict[str, Any]]:
        drv = ctx.driver
        loaded = await drv.evaluate("() => typeof window.axe !== 'undefined'")
        if not loaded:
            if not AXE_PATH.exists():
                raise RuntimeError("axe.min.js not vendored")
            await drv.page.add_script_tag(content=AXE_PATH.read_text(encoding="utf-8"))
        res = await drv.evaluate(
            """async () => {
              const r = await axe.run(document, {
                runOnly: { type: 'tag', values: ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'best-practice'] },
                resultTypes: ['violations'],
              });
              return r.violations.map(v => ({ id: v.id, impact: v.impact, help: v.help, helpUrl: v.helpUrl,
                description: v.description, tags: v.tags,
                nodes: v.nodes.slice(0, 10).map(n => ({ target: n.target, failureSummary: n.failureSummary })) }));
            }"""
        )
        # 'region' (content outside landmarks) is noisy best-practice; keep the rest
        return [v for v in res if v.get("id") not in ("region",)]

    def _fallback(self, ctx: OracleContext) -> list[Finding]:
        out = []
        for el in iter_elements(ctx.obs.tree):
            if el.extra.get("missing_label"):
                ident = el.extra.get("dom_id") or el.name or el.role
                out.append(
                    ctx.finding(
                        self.name,
                        title=f"Accessibility: {el.role} has no accessible name ({ident})",
                        description=f"The {el.role} '{ident}' has no label, aria-label or title.",
                        severity="major",
                        category="accessibility",
                        confidence=0.85,
                        wcag=["1.3.1", "4.1.2"],
                        dedupe_key=f"axe|label|#{ident}",
                    )
                )
        return out


class PerformanceOracle:
    name = "performance"
    platforms = WEB
    SLOW_LOAD_MS = 3000
    SLOW_LCP_MS = 2500
    SLOW_REQUEST_MS = 3000

    async def check(self, ctx: OracleContext) -> list[Finding]:
        out: list[Finding] = []
        perf = ctx.obs.perf or {}
        page = _path(ctx.obs.url or "")
        if ctx.is_new_screen:
            load = perf.get("load_ms")
            if load and load > self.SLOW_LOAD_MS:
                out.append(
                    self._f(ctx, f"Slow page load: {page} took {load / 1000:.1f}s", f"load|{page}", load)
                )
            lcp = perf.get("lcp_ms")
            if lcp and lcp > self.SLOW_LCP_MS:
                out.append(self._f(ctx, f"Slow LCP on {page}: {lcp / 1000:.1f}s", f"lcp|{page}", lcp))
        for n in ctx.obs.network:
            if n.duration_ms and n.duration_ms > self.SLOW_REQUEST_MS and n.resource_type in ("fetch", "xhr"):
                p = _path(n.url)
                out.append(
                    self._f(
                        ctx,
                        f"Slow request: {n.method} {p} took {n.duration_ms / 1000:.1f}s",
                        f"slowreq|{p}",
                        n.duration_ms,
                    )
                )
        return out

    def _f(self, ctx: OracleContext, title: str, key: str, ms: float) -> Finding:
        return ctx.finding(
            self.name,
            title=title,
            description=title + ".",
            severity="minor",
            category="performance",
            confidence=0.9,
            expected="Pages load in < 3 s; API calls answer in < 3 s.",
            actual=f"{ms / 1000:.1f}s",
            dedupe_key=f"perf|{key}",
        )


class BrokenLinkOracle:
    """Checks same-host links on each new screen once per run (via the browser context, so cookies apply)."""

    name = "broken_links"
    platforms = WEB
    MAX_PER_SCREEN = 15

    async def check(self, ctx: OracleContext) -> list[Finding]:
        if (
            ctx.is_error_page
            or not ctx.is_new_screen
            or ctx.driver is None
            or not getattr(ctx.driver, "page", None)
        ):
            return []
        checked: dict[str, int] = ctx.state.setdefault("checked_links", {})
        base = ctx.obs.url or ""
        allowed = ctx.app.allowed_hosts()
        out: list[Finding] = []
        n = 0
        for el in iter_elements(ctx.obs.tree):
            href = el.extra.get("href")
            if el.role != "link" or not href or href.startswith(("#", "javascript:", "mailto:", "tel:")):
                continue
            url = urljoin(base, href).split("#")[0]
            if url in checked or not host_allowed(url, allowed):
                continue
            n += 1
            if n > self.MAX_PER_SCREEN:
                break
            try:
                resp = await ctx.driver.page.request.get(url, timeout=8000, max_redirects=5)
                checked[url] = resp.status
            except Exception:
                checked[url] = 0
            status = checked[url]
            if status >= 400 or status == 0:
                out.append(
                    ctx.finding(
                        self.name,
                        title=f"Broken link: '{el.name}' → {_path(url)} ({status or 'unreachable'})",
                        description=f"The link '{el.name}' on {_path(base)} points to {url}, which returns "
                        f"{status or 'no response'}.",
                        severity="minor",
                        category="content",
                        confidence=0.95,
                        expected="Links lead to existing pages.",
                        actual=f"HTTP {status}",
                        evidence=Evidence(
                            request=f"GET {url} -> {status}", element={"label": el.name, "href": href}
                        ),
                        dedupe_key=f"net|GET|{_path(url)}|{status}",
                    )
                )
        return out


ORACLES: list[Oracle] = [
    ConsoleErrorOracle(),
    NetworkErrorOracle(),
    BrokenImageOracle(),
    TextOverflowOracle(),
    AxeAccessibilityOracle(),
    PerformanceOracle(),
    BrokenLinkOracle(),
]
