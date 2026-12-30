# Agensi listing: QA Agent – AI Exploratory Testing

Copy each section into the matching field of the Agensi submit form. Agensi's terms (6.3a) forbid outbound links in the name, summary, description, FAQ, limitations and support text, so nothing below contains a URL. The skill files themselves contain the install URL, which is allowed.

---

## Name (max 60 chars)

QA Agent – AI Exploratory Testing

## Summary (max 300 chars)

Let your coding agent explore-test your web and Android apps. This skill sets up and drives the free qa-agent CLI: Playwright for browsers, Appium for Android. You get findings with screenshots, repro steps and Markdown, HTML or PDF reports. Runs locally; works offline without an API key.

(289 characters)

## What it does (3-6 items, each starts with a verb)

1. Installs and checks the local qa-agent CLI (git, uv, Playwright Chromium) and runs its `qa doctor` environment check.
2. Writes app configs with a host allowlist, budgets, a destructive-action guard and test accounts referenced by env-var name.
3. Runs exploratory, scripted (YAML) and hybrid tests on web apps with Playwright and on Android apps with Appium + UiAutomator2.
4. Collects evidence from the run folder: step screenshots, UI trees, network HAR and video.
5. Generates bug, test-execution, accessibility and release-readiness reports, and summarizes findings with severity and repro steps.
6. Diagnoses failed runs from real exit codes and error messages, without lowering safety settings.

## Who it's for (optional, up to 4)

- **Solo developers** who want a quick bug sweep of a staging site before release.
- **QA engineers** who want exploratory sessions and YAML regression cases driven from their agent.
- **Mobile developers** testing Android builds on an emulator.
- **Teams with CI** who want exit codes that fail a build on major bugs.

## Description ("About this skill", Markdown)

**Manual exploratory testing is slow, and scripted tests only find what you thought to check.** QA Agent pairs your AI coding agent with qa-agent, an open-source exploratory tester that runs on your machine. It drives a real browser or Android device, tries to break forms and flows like a tester would, and records every bug with evidence.

**How it works**

This skill is an instruction layer, not a second test engine. It teaches your agent to install the qa-agent CLI, configure your app, run it, and report only what the run actually produced.

**Web testing (Playwright)**
- Exploratory runs from a charter ("try to break checkout"), with optional personas: first-time user, power user, screen reader, slow network.
- Scripted YAML test cases in plain-language steps, plus hybrid mode that keeps exploring after each case.
- Built-in checks: HTTP 5xx and 4xx errors, console and page errors, broken images and links, text overflow, axe-core accessibility with WCAG tags, performance, dead ends, stuck loading, no-op actions.

**Android testing (Appium + UiAutomator2)**
- Exploration inside your app's package on an emulator or device.
- Checks for crashes, ANRs, process deaths, missing content descriptions and slow screen transitions.

**Evidence and reports**
- A screenshot and UI tree for every step, plus network HAR and video for web runs.
- Findings with severity, expected vs actual, repro steps and the screenshot that shows the bug, deduplicated across runs.
- Bug, test-execution, accessibility and release-readiness reports as HTML, Markdown or PDF.
- CI-friendly exit codes: 0 clean, 1 bugs at or above your threshold, 2 run error, 3 usage error.

**Safe by default**
- The agent asks before installing, before testing a new app, and before any run that sends screenshots to an LLM provider.
- A host allowlist keeps the browser on your app.
- Destructive actions (delete, pay, unsubscribe and others) are guarded and skipped in unattended runs.
- Credentials are referenced by env-var name and redacted from logs and reports; the agent never reads your `.env`.
- No fabricated results: the agent reports only real runs and files.

Screenshots of the web interface show qa-agent's optional dashboard. The skill itself works through the command line.

**AI optional.** Without an API key, qa-agent runs an offline heuristic explorer with deterministic checks; nothing leaves your machine. With an Anthropic or OpenRouter key it adds semantic bug judgment. On the bundled buggy demo shop, the offline explorer found 13 of 15 planted bugs in 80 steps.

## Technical details (optional)

- Upstream: qa-agent 0.1.0 (Python 3.11+, FastAPI, Playwright, Appium-Python-Client), open source on GitHub. The skill includes the install command.
- Package: SKILL.md, five reference guides, and one read-only Node.js environment check (no network, no shell, no dependencies).
- Everything runs locally. Data stays in a local SQLite database and a `runs/` folder.
- Optional dashboard (React) for live runs and triage; not required by the skill.

## Compatibility note

Requires git and uv on your machine; uv installs Python 3.11+. Playwright Chromium is downloaded at setup (~150 MB). Android needs adb, an emulator or device, and Appium 2 with UiAutomator2. Node.js 18+ is optional, for the environment check. Works with agents that can run shell commands, such as Claude Code, Codex CLI, Cursor and Gemini CLI.

## See it in action (700+ chars recommended)

> **Request:** "Explore-test the demo shop running on 127.0.0.1:8765 for 25 steps and tell me what's broken."

**What the agent does:** it runs `qa doctor`, then an offline run (no API key, so nothing leaves the machine):
`uv run qa run --app ../configs/example-web.yaml --platform web --mode explore --llm heuristic --max-steps 25 --max-minutes 5 --headless --report bug:md`

**Result** (real output from the bundled demo shop, which has planted bugs; trimmed):

```
Status: completed
Stopped: step budget reached (25)
Steps 25 · 0.5 min · $0.00 · findings: major 7, minor 5
Report: runs/9a3d970c1ae0/reports/bug-report-9a3d970c1ae0-20261230-074101.md
```

**Agent's summary:**

12 findings in 25 steps (7 major, 5 minor), all from deterministic checks:

- **[major] Server error: POST /api/profile → 500.** Saving a profile with the display name "Ana 🚀 Łódź" returns 500. Repro: sign in → Profile → type the name → Save profile. Evidence: step screenshot plus the failing request.
- **[major] Uncaught JavaScript error:** "Cannot read properties of undefined (reading 'length')" on the product page.
- **[major] Negative amount displayed: "-$76.00"** after typing -1 into Quantity and adding to cart.
- **[major] Broken link:** 'Terms' → /terms.html returns 404.
- **[major] Raw 'undefined' shown to the user:** "Error 500: undefined".
- **[major] Accessibility:** form elements without labels; insufficient color contrast.
- **[minor]** "Save for later" does nothing; recommendations spinner stuck for 6 s (request took 8.0 s); product name overflows its card; broken image /img/mouse-missing.png.

Login steps in the report appear as `{{env:QA_DEMO_USER}}`; real credentials are never written out. The full Markdown report with screenshots is in the run folder.

## Categories (up to 3; the first decides the category page)

1. Testing & Debugging
2. Mobile Development
3. Frontend & Web Apps

## Tags / use cases

exploratory-testing, qa, playwright, appium, android, web-testing, bug-reports, accessibility, e2e-testing, test-automation, regression-testing, ci

Use cases: smoke test a staging site before release; find bugs in a checkout flow; accessibility audit; run YAML regression cases; explore an Android build on an emulator; generate a release-readiness report.

## Pricing

Free.

## Limitations (optional, recommended)

- Runs on your machine only. Agensi does not host browsers, devices or MCP servers.
- iOS is not supported yet.
- Android support is implemented and unit-tested; end-to-end use needs your own emulator or device and an Appium server.
- Without an LLM key, only deterministic checks run (no semantic judgment).
- Exporting to Jira, Linear and Slack is not implemented upstream; GitHub Issues export is available from the qa-agent dashboard.
- Use only on apps you own or may test, in staging or test environments with test accounts.

## FAQ (optional)

**Does it send my app's data anywhere?** Only if you configure an LLM key, in which case screenshots and UI text go to that provider. The agent asks first. Offline mode sends nothing.

**Will it place orders or delete things?** Destructive actions are guarded. In agent-run (unattended) mode they are skipped, not performed.

**Do I need to pay for anything?** The skill and qa-agent are free. An LLM key is optional and billed by its provider.

**Is there an MCP server?** No. The skill drives the qa-agent command-line tool directly.

## Intro for marketplace visitors

Point your coding agent at a staging URL or an Android build, and it explores like a tester: clicking, typing and trying edge cases. It comes back with real bugs, screenshots and repro steps. Free and open source, and it runs on your machine.

## Logo and screenshots

- Logo: `agensi-skill/logo.png` (512x512 PNG; editable source: `logo.svg`).
- Screenshots, in upload order (all from real runs against the bundled demo shop):
  1. `docs/screenshots/live-run.png`: the agent testing a page, live (optional dashboard)
  2. `docs/screenshots/findings.png`: findings by severity (optional dashboard)
  3. `agensi-skill/bug-report.png`: one finding from an HTML bug report, with repro steps and evidence
  4. `docs/screenshots/scripted-results.png`: a scripted test, step by step (optional dashboard)
  5. `docs/screenshots/test-case-editor.png`: a plain-English YAML test case (optional dashboard)
