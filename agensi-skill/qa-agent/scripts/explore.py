#!/usr/bin/env python3
"""Run browser steps with Playwright, check every page for bugs, save evidence.

    python explore.py --url http://127.0.0.1:3000/ [--steps steps.json] [--out DIR]
                      [--allow-host HOST] [--mobile] [--headed]

Each run replays the whole steps file in a fresh browser, so the steps are also the repro steps.
Touches only: the --url site and what it loads, the steps file, a new --out folder, and environment
variables that a step names as {{env:QA_...}}. Runs no other programs.

Exit codes: 0 clean, 1 problems or a failed step, 2 run error, 3 usage error.
"""

import argparse
import json
import os
import re
import sys
import time
from pathlib import Path
from urllib.parse import quote, quote_plus, urljoin, urlsplit

ACTIONS = {  # action -> keys it needs
    "goto": {"path"}, "click": set(), "fill": {"value"}, "select": {"value"}, "check": set(),
    "press": {"key"}, "back": set(), "reload": set(), "wait": {"ms"},
    "expect_text": {"text"}, "expect_no_text": {"text"}, "expect_url": {"text"},
}
TARGETED = {"click", "fill", "select", "check"}
KEYS = {"do", "css", "role", "name", "nth", "times", "confirmed", "path", "value", "key", "ms", "text"}
SECRET = re.compile(r"\{\{env:(QA_[A-Z0-9_]+)\}\}")
RISKY = re.compile(
    r"\b(delete|erase|wipe|pay|purchase|buy now|place (the |your )?order|confirm order|transfer|"
    r"unsubscribe|deactivate|close account|cancel (my )?(subscription|plan|account)|refund)\b", re.I)
SETTLE_S = 4.0

# Runs in the page: reads it, never changes it.
AUDIT_JS = r"""
() => {
  const vis = e => { const r = e.getBoundingClientRect(), s = getComputedStyle(e);
    return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none'; };
  const txt = e => (e.innerText || '').replace(/\s+/g, ' ').trim();
  const css = e => {
    const one = s => { try { return document.querySelectorAll(s).length === 1; } catch { return false; } };
    if (e.id && one('#' + CSS.escape(e.id))) return '#' + CSS.escape(e.id);
    const n = e.getAttribute('name');
    if (n) { const s = `${e.localName}[name=${JSON.stringify(n)}]`; if (one(s)) return s; }
    const parts = [];
    for (let x = e; x && x !== document.documentElement; x = x.parentElement) {
      if (x.id && one('#' + CSS.escape(x.id))) { parts.unshift('#' + CSS.escape(x.id)); break; }
      const same = [...(x.parentElement ? x.parentElement.children : [])].filter(y => y.localName === x.localName);
      parts.unshift(x.localName + (same.length > 1 ? `:nth-of-type(${same.indexOf(x) + 1})` : ''));
    }
    return parts.join(' > ');
  };
  const label = e => {
    const by = (e.getAttribute('aria-labelledby') || '').split(/\s+/).filter(Boolean)
      .map(i => document.getElementById(i)).filter(Boolean).map(txt).join(' ');
    return e.getAttribute('aria-label') || by || [...(e.labels || [])].map(txt).join(' ') || e.title || '';
  };
  const P = [], add = (severity, title, where) => P.push({ severity, title, where: where || '' });
  const q = s => [...document.querySelectorAll(s)];

  if (!document.title.trim()) add('minor', 'Page has no title');
  if (!document.documentElement.lang) add('minor', 'Page does not declare its language');
  for (const i of q('img')) {
    if (i.complete && i.currentSrc && !i.naturalWidth) add('minor', 'Broken image: ' + i.currentSrc.slice(0, 150), css(i));
    if (!i.hasAttribute('alt')) add('minor', 'Image has no alt text', css(i));
  }
  const fields = q('input:not([type=hidden]):not([type=submit]):not([type=button]),select,textarea').filter(vis);
  for (const f of fields) if (!label(f)) add('major', 'Form field has no label', css(f));
  for (const b of q('button,a[href]').filter(vis))
    if (!txt(b) && !label(b) && !b.querySelector('img[alt]:not([alt=""]),svg title')) add('major', 'Button or link has no name', css(b));
  if (document.documentElement.scrollWidth > innerWidth + 2) add('minor', 'Page scrolls sideways at this screen size');

  const body = txt(document.body);
  const raw = body.match(/.{0,30}(\bundefined\b|\bNaN\b|\[object Object\]).{0,20}/);
  if (raw) add('major', 'Raw code value shown to the user: "' + raw[0].trim() + '"');

  const sel = 'a[href],button,input:not([type=hidden]),select,textarea,[role=button],[role=link],[role=tab],[role=menuitem],[role=checkbox],[contenteditable=true]';
  const elements = q(sel).filter(vis).slice(0, 120).map(e => {
    const o = { css: css(e), kind: e.getAttribute('role') || (e.localName === 'input' ? 'input:' + e.type : e.localName),
                name: (label(e) || txt(e) || e.placeholder || '').slice(0, 80) };
    if (['input', 'textarea', 'select'].includes(e.localName) && e.type !== 'password')
      o.value = e.type === 'checkbox' || e.type === 'radio' ? e.checked : String(e.value).slice(0, 80);
    if (e.localName === 'a') o.href = e.getAttribute('href').slice(0, 120);
    if (e.disabled) o.disabled = true;
    return o;
  });
  return { title: document.title, text: body.slice(0, 1500), elements, problems: P,
           signature: JSON.stringify([location.href, body, document.body.innerHTML.length,
             document.querySelectorAll('[open],[aria-expanded=true]').length, scrollY, elements]) };
}
"""

# Text of the thing about to be activated: the element, or the submit button Enter would press.
INTENT_JS = r"""
(e) => { const f = e.form && !['BUTTON', 'A'].includes(e.tagName) && e.type !== 'submit' && e.type !== 'button'
             ? e.form.querySelector('button:not([type=button]):not([type=reset]),input[type=submit]') : null;
  return [e, f].filter(Boolean).map(x => [x.innerText, x.getAttribute('aria-label'), x.title,
    ['submit', 'button'].includes(x.type) ? x.value : ''].filter(Boolean).join(' ')).join(' ').slice(0, 300); }
"""


class UsageError(Exception):
    pass


def load_steps(path):
    try:
        steps = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise UsageError(f"cannot read steps file: {e}")
    if not isinstance(steps, list) or len(steps) > 200:
        raise UsageError("steps file must be a JSON list of at most 200 steps")
    for i, s in enumerate(steps, 1):
        if not isinstance(s, dict) or s.get("do") not in ACTIONS:
            raise UsageError(f'step {i}: "do" must be one of {", ".join(ACTIONS)}')
        bad = [f"unknown key {k}" for k in set(s) - KEYS] + [f"missing {k}" for k in ACTIONS[s['do']] - set(s)]
        if s["do"] in TARGETED and not (s.get("css") or s.get("role")):
            bad.append("needs css, or role with name")
        for k in set(s) & KEYS - {"confirmed"}:
            top = {"ms": 30000, "times": 10, "nth": 500}.get(k)
            if not (isinstance(s[k], str) if top is None else type(s[k]) is int and 0 <= s[k] <= top):
                bad.append(f"{k} must be " + ("text" if top is None else f"a whole number up to {top}"))
        raw = json.dumps(s)
        if "{{env:" in SECRET.sub("", raw) or (s["do"] != "fill" and SECRET.search(raw)):
            bad.append("{{env:NAME}} works only in a fill value, and NAME must start with QA_")
        if bad:
            raise UsageError(f"step {i}: {'; '.join(bad)}")
    return steps


def load_secrets(steps):
    names = {n for s in steps for n in SECRET.findall(s.get("value", ""))}
    missing = [n for n in sorted(names) if not os.environ.get(n)]
    if missing:
        raise UsageError("these variables are not set, so the run was not started: " + ", ".join(missing))
    return {n: os.environ[n] for n in names}


def describe(s):
    target = s.get("name") or s.get("css") or s.get("role") or ""
    extra = s.get("path") or s.get("value") or s.get("key") or s.get("text") or (f"{s['ms']} ms" if "ms" in s else "")
    return " ".join(x for x in [s["do"], f'"{target}"' if target else "", extra and f"-> {extra}",
                                f"x{s['times']}" if s.get("times", 1) > 1 else ""] if x)


class Run:
    def __init__(self, page, base, hosts, out, secrets):
        self.page, self.base, self.hosts, self.out, self.secrets = page, base, hosts, out, secrets
        self.problems, self.steps, self.pending = {}, [], set()
        self.index, self.requests, self.accept, self.last_url = 0, 0, False, base
        page.on("pageerror", lambda e: self.add("major", f"Uncaught JavaScript error: {str(e).splitlines()[0][:200]}"))
        page.on("console", self.on_console)
        page.on("dialog", self.on_dialog)
        page.on("popup", self.on_popup)
        page.on("request", self.on_request)
        page.on("response", self.on_response)
        page.on("requestfinished", self.pending.discard)
        page.on("requestfailed", self.on_failed)

    def clean(self, text):
        for name, val in self.secrets.items():
            for form in {val, quote(val), quote_plus(val), json.dumps(val)[1:-1]}:
                text = text.replace(form, "{{env:%s}}" % name)
        return text

    def add(self, severity, title, where=""):
        p = self.problems.setdefault(self.clean(title), {
            "severity": severity, "title": self.clean(title), "where": self.clean(where),
            "url": self.clean(self.page.url), "first_step": self.index, "count": 0})
        p["count"] += 1

    def activity(self):  # requests plus dialogs, new tabs, errors
        return self.requests, sum(p["count"] for p in self.problems.values())

    def on_console(self, m):
        if m.type == "error" and "Failed to load resource" not in m.text:  # those are reported as HTTP errors
            self.add("minor", f"Console error: {m.text[:200]}")

    def on_dialog(self, d):
        self.add("info", f"Browser dialog ({'accepted' if self.accept else 'dismissed'}): {d.message[:150]}")
        d.accept() if self.accept else d.dismiss()

    def on_popup(self, p):
        self.add("info", "A new tab was opened and closed again")
        p.close()

    def short(self, req):
        u = urlsplit(req.url)
        return f"{req.method} {u.path}" if u.hostname in self.hosts else f"{req.method} {u.hostname}{u.path}"

    def on_request(self, r):
        self.requests += 1
        if r.resource_type != "eventsource":  # live streams never finish
            self.pending.add(r)

    def on_response(self, r):
        if r.status >= 400 and not r.url.endswith("/favicon.ico"):
            self.add("major" if r.status >= 500 or r.request.is_navigation_request() else "minor",
                     f"HTTP {r.status}: {self.short(r.request)}")

    def on_failed(self, r):
        self.pending.discard(r)
        if "ERR_ABORTED" not in (r.failure or "") and "BLOCKED_BY_CLIENT" not in (r.failure or ""):
            self.add("minor", f"Request failed: {self.short(r)} ({r.failure})")

    def allowed(self, url):
        u = urlsplit(url)
        return u.scheme in ("about", "blob", "data") or (u.scheme in ("http", "https") and u.hostname in self.hosts)

    def guard(self, route):
        r = route.request
        try:
            top = r.is_navigation_request() and r.frame.parent_frame is None
        except Exception:  # the first request of a new tab has no frame yet
            top = r.is_navigation_request()
        if top and not self.allowed(r.url):
            self.add("info", f"Blocked: link leaves the site for {urlsplit(r.url).hostname}")
            route.abort("blockedbyclient")
        else:
            route.continue_()

    def settle(self):
        end, last = time.monotonic() + SETTLE_S, None
        while True:
            self.page.wait_for_timeout(300)
            try:
                now = self.page.evaluate(AUDIT_JS)
            except Exception:  # the page is navigating
                now = None
            if now and last and now["signature"] == last["signature"] and not self.pending:
                return now
            last = now
            if time.monotonic() > end:
                for r in list(self.pending):
                    self.add("minor", f"Still loading after {SETTLE_S:.0f} s: {self.short(r)}")
                return now or self.page.evaluate(AUDIT_JS)

    def locate(self, s):
        loc = self.page.locator("css=" + s["css"]) if s.get("css") else \
            self.page.get_by_role(s["role"], name=s.get("name"), exact=bool(s.get("name")))
        return loc.nth(s["nth"]) if "nth" in s else loc

    def act(self, s):
        """Do one step. Returns (status, detail)."""
        do, page = s["do"], self.page
        self.accept = s.get("confirmed") is True
        if do in ("expect_text", "expect_no_text", "expect_url"):
            has = s["text"] in (page.url if do == "expect_url" else page.locator("body").inner_text())
            return ("ok", "") if has != (do == "expect_no_text") else ("failed", "expectation not met")
        if do == "goto":
            url = urljoin(self.base, s["path"])
            if not self.allowed(url) or urlsplit(url).scheme not in ("http", "https"):
                return "skipped", "address is outside the allowed site"
            page.goto(url, wait_until="load", timeout=20000)
        elif do == "back":
            page.go_back(timeout=20000)
        elif do == "reload":
            page.reload(timeout=20000)
        elif do == "wait":
            page.wait_for_timeout(s["ms"])
        else:
            loc = self.locate(s) if do in TARGETED or s.get("css") or s.get("role") else page.locator("*:focus")
            if do in ("click", "check", "press"):
                risk = RISKY.search(loc.evaluate(INTENT_JS, timeout=5000)) if do != "press" or s["key"] in ("Enter", "Space", " ") else None
                if risk and not self.accept:
                    return "skipped", f'risky action ("{risk.group(0)}"): ask the user, then set "confirmed": true'
            if do == "fill":
                if SECRET.search(s["value"]):
                    loc.evaluate("e => e.setAttribute('data-qa-secret', '')", timeout=5000)
                loc.fill(SECRET.sub(lambda m: self.secrets[m.group(1)], s["value"]), timeout=5000)
            elif do == "select":
                loc.select_option(s["value"], timeout=5000)
            elif do == "check":
                loc.check(timeout=5000)
            elif do == "press":
                loc.press(s["key"], timeout=5000)
            else:
                loc.scroll_into_view_if_needed(timeout=5000)
                seen, before = self.activity(), page.evaluate(AUDIT_JS)
                loc.click(click_count=max(1, s.get("times", 1)), timeout=5000)
                now = self.settle()
                if now["signature"] == before["signature"] and self.activity() == seen:
                    self.add("minor", f'Nothing happens when clicking "{s.get("name") or s.get("css") or s["role"]}"')
        return "ok", ""

    def step(self, s):
        self.index += 1
        try:
            status, detail = self.act(s)
        except Exception as e:
            status, detail = "failed", str(e).splitlines()[0][:200]
        state = self.settle()
        if not self.allowed(self.page.url):  # e.g. a redirect
            if not self.page.url.startswith("chrome-error:"):
                self.add("info", f"Left the site for {urlsplit(self.page.url).hostname}; went back")
            self.page.goto(self.last_url)
            state = self.settle()
        if urlsplit(self.page.url).scheme in ("http", "https"):
            self.last_url = self.page.url
            for p in state["problems"]:
                self.add(p["severity"], p["title"], p["where"])
        shot = f"{self.index:03d}.png"
        self.page.screenshot(path=str(self.out / shot), mask=[self.page.locator("[data-qa-secret],input[type=password]")])
        self.steps.append({"step": self.index, "action": self.clean(describe(s)), "status": status, "detail": self.clean(detail), "url": self.clean(self.page.url), "screenshot": shot})
        return status, state


ORDER = {"major": 0, "minor": 1, "info": 2}


def write_report(out, res):
    def md(t):  # page text must stay plain text in the report
        return re.sub(r"([\\`*_\[\]<>|#!])", r"\\\1", t.replace("\n", " "))
    lines = ["# QA run report", "", md(res["url"]), "", res["summary"], "", "## Problems", ""]
    lines += [f"- **{p['severity']}** {md(p['title'])} (step {p['first_step']}, {md(p['url'])})" for p in res["problems"]] \
        or ["No problems found by the automatic checks."]
    lines += ["", "## Steps"]
    for s in res["steps"]:
        lines += ["", f"### {s['step']}. {md(s['action'])} - {s['status']}", "", md(s['detail']), "",
                  f"![Screen after step {s['step']}]({s['screenshot']})"]
    (out / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main():
    ap = argparse.ArgumentParser(description="Run browser steps, check pages, save evidence.")
    ap.add_argument("--url", required=True, help="start page")
    ap.add_argument("--steps", help="JSON list of steps (optional)")
    ap.add_argument("--out", help="new folder for results (default: qa-runs/<time>)")
    ap.add_argument("--allow-host", action="append", default=[], help="another host the browser may open")
    ap.add_argument("--mobile", action="store_true", help="use a 390x844 phone-sized screen")
    ap.add_argument("--headed", action="store_true", help="show the browser window")
    a = ap.parse_args()
    u = urlsplit(a.url)
    if u.scheme not in ("http", "https") or not u.hostname or u.username or u.password:
        raise UsageError("--url must be an http:// or https:// address without a user name or password in it")
    steps = load_steps(a.steps) if a.steps else []
    secrets = load_secrets(steps)
    out = Path(a.out or Path("qa-runs") / time.strftime("%Y%m%d-%H%M%S"))
    if out.exists():
        raise UsageError(f"{out} already exists; choose a new --out folder")
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        raise UsageError("Playwright is not installed; see references/setup.md")
    out.mkdir(parents=True)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=not a.headed)
        size = {"width": 390, "height": 844} if a.mobile else {"width": 1280, "height": 800}
        ctx = browser.new_context(viewport=size, is_mobile=a.mobile, has_touch=a.mobile, service_workers="block")
        run = Run(ctx.new_page(), a.url, {u.hostname, *a.allow_host}, out, secrets)
        ctx.route("**/*", run.guard)
        status, state = run.step({"do": "goto", "path": a.url})
        for s in steps:
            if status == "failed" and not run.steps[-1]["action"].startswith("expect_"):
                break  # later steps would run on the wrong screen
            status, state = run.step(s)
        browser.close()
    problems = sorted(run.problems.values(), key=lambda p: (ORDER[p["severity"]], p["first_step"]))
    count = {k: sum(p["severity"] == k for p in problems) for k in ORDER}
    failed, skipped = (sum(s["status"] == k for s in run.steps) for k in ("failed", "skipped"))
    not_run = len(steps) + 1 - len(run.steps)
    res = {"url": a.url, "summary": f"{count['major']} major, {count['minor']} minor, {count['info']} notes; "
           f"{failed} failed, {skipped} skipped, {not_run} not run", "problems": problems, "steps": run.steps,
           "page_now": json.loads(run.clean(json.dumps({"url": run.last_url, **{k: state[k] for k in ("title", "text", "elements")}},
                                                       ensure_ascii=False)))}
    (out / "result.json").write_text(json.dumps(res, indent=1, ensure_ascii=False), encoding="utf-8")
    write_report(out, res)
    print(f"{len(run.steps)} steps: {res['summary']}\nResults: {out}")
    for s in run.steps:
        print(f"  {s['step']:>3} {s['status']:<7} {s['action']}" + (f"  ({s['detail']})" if s["detail"] else ""))
    for p in problems:
        print(f"  [{p['severity']}] {p['title']}  (step {p['first_step']})")
    print("Page now:", json.dumps(res["page_now"], ensure_ascii=False))
    return 1 if count["major"] or count["minor"] or failed else 0


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace")
    try:
        sys.exit(main())
    except UsageError as err:
        print(f"explore: {err}", file=sys.stderr)
        sys.exit(3)
    except Exception as err:
        print(f"explore: run error: {type(err).__name__}: {str(err).splitlines()[0][:300]}", file=sys.stderr)
        sys.exit(2)
