# Build "QA Agent": an AI exploratory tester for web and Android apps

You are building a complete, working product from scratch in this repository. Work autonomously and keep going phase by phase until the whole Definition of Done (bottom of this file) is met. Do not stop after scaffolding. Do not ask me questions unless you are truly blocked. When something is ambiguous, pick the most reasonable option, record it in `DECISIONS.md`, and move on.

## 0. Working method (follow this the whole time)

1. Start by creating `PROGRESS.md`: a checklist of every phase and task below. Update it as you go (`[ ]` → `[x]`). If you lose context or get restarted, re-read `PROGRESS.md`, `DECISIONS.md` and this file, then continue from the first unchecked item.
2. Create a `CLAUDE.md` with build/run/test commands and the architecture summary, so future sessions have context.
3. Work in small, verifiable steps. After each task: run the linters and tests, fix failures, then tick the box. Make a git commit at the end of every phase with a clear message.
4. Never mark a task done unless you actually ran it and saw it work. "Should work" doesn't count.
5. Write tests as you go: unit tests for pure logic, integration tests for drivers and the agent loop (using the demo app from Phase 1 and a mocked LLM).
6. If a phase needs something this machine doesn't have (an Android emulator, an API key), build it fully anyway. Cover it with mocks or fakes, have it fail with a clear message when the dependency is missing, note it in `PROGRESS.md` under "Needs manual verification", and keep going.

## 1. Product summary

QA Agent drives a real app the way a human tester would. It looks at the screen, taps, types and navigates, decides what to try next, detects bugs, and produces a QA report with evidence.

- **Platforms now:** Web (Playwright) and Android (Appium + UIAutomator2, emulator).
- **Platform later:** iOS (Appium + XCUITest). Build the abstraction and a stub driver now. Do not implement it.
- **Primary mode:** Exploratory testing from a charter ("explore checkout as a new user, try to break it").
- **Secondary mode:** Scripted test cases that I write in YAML using plain-English steps, with an optional "explore after" step.
- **Users:** me first, then my team. Single-user local mode by default, but the data model and API must not prevent multi-user later (have a `users`/`owner` concept, no hard-coded single-user assumptions).
- **Interfaces:** a CLI and a local web dashboard (the main UI).

## 2. Tech stack (use these unless you hit a hard blocker)

- **Backend / agent:** Python 3.11+, `uv` for dependency management, FastAPI, Pydantic v2, SQLAlchemy + SQLite (Postgres-ready), Alembic migrations.
- **Drivers:** `playwright` (Python), `Appium-Python-Client`.
- **LLM:** Anthropic Python SDK with tool use and vision. Model ID comes from env `QA_AGENT_MODEL`, with a sensible current Claude default. API key from `ANTHROPIC_API_KEY`. Put every LLM call behind an `LLMClient` interface so it can be mocked in tests and swapped later.
- **Frontend:** React + TypeScript + Vite, Tailwind CSS, shadcn/ui components, TanStack Query, React Router. Live updates over WebSocket or SSE.
- **Quality:** ruff + mypy (backend), eslint + tsc (frontend), pytest, vitest, and Playwright for a few frontend end-to-end tests.
- **Packaging:** `make dev` (or `just dev`) starts backend + frontend. Add a `docker-compose.yml` for the dashboard and API.

## 3. Architecture

```
qa-agent/
  backend/
    qa_agent/
      drivers/      base.py  web.py  android.py  ios.py (stub)  ui_tree.py
      agent/        loop.py  explorer.py  scripted.py  app_map.py  attacks.py  prompts/  llm.py
      oracles/      base.py  common.py  web.py  android.py
      reporting/    findings.py  html_report.py  markdown_report.py  exporters/ (jira.py, linear.py, github.py, slack.py as stubs with interfaces)
      api/          FastAPI routers: apps, runs, test_cases, findings, reports, ws
      db/           models, migrations
      runner/       background run execution + cancellation
      config.py
      cli.py
    tests/
  frontend/
  demo-apps/
    buggy-shop-web/       # deliberately buggy web app used for testing (see Phase 1)
  test_cases/             # example YAML test cases
  configs/                # example app configs
  runs/                   # run artifacts (gitignored)
```

### 3.1 Driver interface (the core abstraction)

```python
class Driver(Protocol):
    platform: Literal["web", "android", "ios"]
    capabilities: set[str]   # e.g. {"navigate_url", "back", "rotate", "background_app", "network_logs", "console_logs", "set_network"}

    async def start(self, app_config: AppConfig) -> None
    async def observe(self) -> Observation        # screenshot (PNG bytes) + normalized UI tree + logs since last observe + current url/activity
    async def act(self, action: Action) -> ActionResult
    async def reset(self) -> None                 # fresh state: clear storage / reinstall or clear app data
    async def stop(self) -> None
    async def collect_artifacts(self, run_dir: Path) -> Artifacts  # video, HAR or logcat
```

- **Normalized UI tree:** every driver converts its native tree (DOM / accessibility tree, Android UIAutomator XML, later iOS XML) into one schema: `UIElement{id, role, label, text, value, bounds, enabled, focused, clickable, editable, children}`. Element `id`s are short and stable within a single observation (e.g. `e12`), and actions refer to them. The agent never sees raw platform trees.
- **Actions** (Pydantic discriminated union): `tap(element_id | x,y)`, `type(element_id, text, submit?)`, `clear`, `scroll(direction, element_id?)`, `swipe`, `long_press`, `back`, `wait(ms | until_stable)`, `navigate(url)` [web], `rotate` [mobile], `background_app(seconds)` [mobile], `set_network(offline|slow|online)`, `done(reason)`. The loop must reject any action whose capability the driver lacks.
- **Stability:** `observe()` waits for the UI to settle (no network activity / no animation for N ms, with a timeout) before capturing.
- **iOS:** `ios.py` implements the class with every method raising `NotImplementedError("iOS support planned")`. The platform enum, configs, UI and DB all already accept `ios` but show it as "coming soon".

### 3.2 Agent loop (shared by both modes)

`observe → (oracles check) → LLM decides next action via tool call → act → log step → repeat` until the budget runs out, `done` is called, or the user cancels.

- The LLM gets: the charter/test case, a compact text rendering of the UI tree, the screenshot (image), the last N steps, the app-map summary (visited vs. unvisited screens), findings so far, and the remaining budget.
- The LLM responds through tools: `perform_action(action, reasoning)`, `report_finding(title, severity, category, description, expected, actual, confidence)`, `mark_step_result(step_index, status, evidence)` (scripted mode), `finish(summary)`.
- Every step is persisted: action, LLM reasoning (short), screenshot path, UI tree hash, oracle results, timing, token usage.
- **Budgets:** max steps, max minutes, max LLM cost (USD estimate). Stop gracefully when any one is hit.
- **Cost control:** skip the screenshot when the UI tree hash is unchanged and nothing visual is needed. Cap the context size. Track token usage per run.

### 3.3 Exploratory mode
- **App map:** screens identified by a fingerprint (normalized tree structure + url/activity). Store the transitions. Prefer unvisited screens and untried elements (coverage-guided). Persist the map per app so later runs build on it.
- **Attack library** (`attacks.py`) the agent draws from: empty submit, very long input, unicode/emoji/RTL, SQL/HTML-like strings (harmless payloads only), negative/zero/huge numbers, double tap/rapid repeat, back mid-flow, refresh mid-flow [web], rotate [mobile], background and resume [mobile], go offline mid-request, deep link / direct URL to an inner page.
- **Optional personas:** first-time user, power user, screen-reader-focused (checks labels), slow network.

### 3.4 Scripted mode
YAML test case format:

```yaml
id: TC-012
title: Apply coupon at checkout
platforms: [web, android]
tags: [checkout, smoke]
preconditions: Logged in as test_user, cart has 1 item
steps:
  - Open the cart
  - Enter coupon "SAVE10" and apply
expect:
  - Total is reduced by 10%
  - A success message is shown
explore_after: 15
```

- The LLM turns each plain-English step into actions, checks each `expect`, and records a result per step and per case: `passed | failed | blocked | error`, with screenshot evidence.
- Test suites are groups of cases, filterable by tags and platform.
- `explore_after: N` hands off to exploratory mode from the end state for N steps.
- Test cases can be created and edited in the dashboard (with YAML validation) and are also loaded from the `test_cases/` folder.

### 3.5 Oracles (bug detection)
Each oracle returns zero or more `Finding`s with severity (`critical|major|minor|trivial`), category (`crash|functional|visual|accessibility|performance|network|ux|content|security-hint`), confidence (0–1), source (`deterministic` vs `llm-judgment`), and evidence (screenshot, log excerpt, request).

- **Common:** dead end (no actionable elements), stuck loading (spinner > N s), visual anomalies (via LLM vision: overlap, truncation, broken images, contrast), expectation mismatch.
- **Web:** console errors and uncaught exceptions, failed requests and 4xx/5xx, axe-core accessibility scan per new screen, basic performance timings (load, LCP where available), broken links.
- **Android:** logcat crashes / FATAL EXCEPTION, ANRs, app process died, missing content descriptions, slow transitions.
- **Dedupe:** merge findings with the same category + screen fingerprint + similar title.

### 3.6 Reproduction steps
For every finding, generate minimal human-readable repro steps from the step log (from the last reset to the finding), plus environment info (platform, browser/device, viewport/screen size, app version/URL, timestamp).

## 4. Safety rails (required)
- **Allowed hosts** (web) / package name (Android) per app config. The agent must never navigate outside them.
- **Destructive-action guard:** a configurable keyword list (delete, pay, purchase, confirm order, transfer, unsubscribe, deactivate…). By default the agent pauses and asks for approval in the dashboard (or skips it in headless CI mode). The rule can be overridden per app for staging environments.
- Credentials and secrets come from env vars or a local `.env`. They are referenced by name in configs, never stored in the DB in plain text, and redacted from logs, screenshots-metadata and reports.
- A clear banner in the UI and the README: use against staging/test environments with test accounts.

## 5. Dashboard UI/UX (main interface)

Design goals: clean, dense-but-calm, developer-tool aesthetic (think Linear / Vercel). Dark and light mode, keyboard-friendly, responsive down to laptop width, with empty states, loading skeletons and error states everywhere. Use consistent severity colors and status badges.

Pages:
1. **Home / Overview:** recent runs, open findings by severity, pass rate trend, a quick "New run" button.
2. **Apps:** list and create/edit app configs (name, platform(s), web base URL + allowed hosts, Android APK path / package / activity, test accounts by env-var name, destructive-action rules, default budgets). iOS is visible but disabled, marked "coming soon".
3. **New Run wizard:** pick app → platform → mode (Exploratory / Scripted / Hybrid) → charter text or select test cases/suite/tags → budget (steps, minutes, cost) → persona (optional) → Start.
4. **Live Run view (showpiece):**
   - Large live screenshot of the current screen, with the targeted element highlighted.
   - Timeline/step list on the side: action, short agent reasoning, oracle hits. Click any step to see its screenshot and UI tree.
   - A live findings panel as bugs are detected.
   - Progress against the budget (steps, time, cost) and coverage (screens discovered).
   - Controls: Pause, Resume, Stop, and Approve/Deny for destructive-action prompts.
   - An app-map mini graph (screens as nodes, transitions as edges).
5. **Run detail (after completion):** summary, findings list, scripted results table (per case and per step), step replay (scrub through screenshots like a video), artifacts (video, HAR/logcat, report downloads).
6. **Findings:** all findings across runs. Filter by app, severity, category, status. Triage: Confirm / Dismiss (false positive) / Mark fixed. Detail view with evidence, repro steps, a "copy as bug report" button and export buttons (Jira/Linear/GitHub stubs). Dismissed findings feed back as "known non-issues" for future runs of that app.
7. **Test Cases:** list, tags, suites, and a YAML editor with validation and a preview of the parsed steps. "Run this case" button.
8. **Reports:** generate and view reports for a run. Types: QA Bug Report, Test Execution Report, Accessibility Audit, Release Readiness (go/no-go with reasons). Export to HTML, Markdown and PDF.
9. **Settings:** API key status (never display the key), model, default budgets, theme.

## 6. CLI
```
qa apps list|add|show
qa run --app <name> --platform web|android --mode explore|scripted|hybrid \
       [--charter "..."] [--cases test_cases/checkout/*.yaml] [--tags smoke] \
       [--max-steps 80 --max-minutes 20 --max-cost 2.00] [--headless] [--persona first-time]
qa report <run-id> --type bug|execution|a11y|release --format html|md|pdf
qa findings list [--app ...] [--severity major+]
qa serve            # start API + dashboard
qa doctor           # check Playwright browsers, Appium server, adb/emulator, API key
```
Exit codes suit CI: non-zero if any test case failed or any finding meets a configurable severity threshold. CLI runs show up in the dashboard too (shared DB).

## 7. Reports (content requirements)
- **QA Bug Report:** executive summary (3–5 bullets), scope/charter, environment, coverage (screens visited, steps, duration), findings grouped by severity, each with title, description, expected vs actual, repro steps, evidence screenshots, confidence and source. Plus a "needs human review" section for low-confidence LLM-judgment findings.
- **Test Execution Report:** pass/fail/blocked counts, per-case table, failed-step details with screenshots.
- **Accessibility Audit:** axe/Android a11y results grouped by WCAG criterion.
- **Release Readiness:** go / no-go / go-with-risks, with the reasoning and the blocking issues.
- HTML reports are self-contained single files (inline images as base64 or bundled), look polished, and print cleanly to PDF.

## 8. Phases (do them in order; each ends with tests passing and a commit)

**Phase 1: Foundation and demo app**
- Repo scaffold, tooling, `PROGRESS.md`, `CLAUDE.md`, `DECISIONS.md`, Makefile, CI workflow (GitHub Actions: lint + test).
- `demo-apps/buggy-shop-web`: a small web shop (login, product list, product page, cart, coupon, checkout, profile form) with **planted, documented bugs** in `demo-apps/buggy-shop-web/PLANTED_BUGS.md`. Include at least 12 of them, e.g. a console error on the product page, a 500 on a specific coupon, a broken image, a missing form label, a negative-quantity bug, a total that doesn't update, a button that does nothing, text overflow on long names, a dead-end page with no navigation, a slow endpoint, wrong validation messages, an unhandled emoji in the profile name. This is the benchmark.

**Phase 2: Drivers**
- `Driver` protocol, `UIElement` schema, `Action` union, Playwright `WebDriver` with the normalized tree, stability waits, console and network capture, video + HAR.
- `AndroidDriver` via Appium/UIAutomator2 with UIAutomator XML → normalized tree, logcat capture, screen recording. Write unit tests on recorded sample XML fixtures so it's tested without an emulator.
- `IOSDriver` stub.
- Tests: the web driver observes and acts on the demo app.

**Phase 3: Agent core and exploratory mode**
- `LLMClient` (real + mock), prompts, tool definitions, the loop, budgets, the app map, the attack library, step persistence, cancellation and pause.
- Oracles (common + web + android).
- Findings model, dedupe, repro-step generation.
- Tests with a scripted mock LLM. Plus a real-LLM smoke test that runs only if `ANTHROPIC_API_KEY` is set.

**Phase 4: Scripted mode**
- YAML schema + validation, the runner, per-step results, suites/tags, `explore_after` hybrid. Example test cases for the demo app in `test_cases/demo/`.

**Phase 5: Backend API, DB and CLI**
- Models: users, apps, runs, steps, findings, test_cases, suites, reports, app_maps. Alembic migrations.
- REST + WebSocket/SSE live run stream. A background runner with a concurrency limit.
- Full CLI including `doctor` and CI exit codes.

**Phase 6: Dashboard**
- Every page in section 5, wired to the real API, with the live run view streaming real events.
- Frontend tests: component tests + Playwright e2e for "create app → start run (mock LLM mode) → see live steps → see findings → generate report".

**Phase 7: Reports and exports**
- All four report types in HTML, Markdown and PDF (e.g. WeasyPrint or Playwright print-to-PDF).
- Exporter interfaces with working "copy as Markdown bug report" and GitHub Issues export (token from env). Jira/Linear/Slack as interface + stub with clear TODOs.

**Phase 8: Hardening and benchmark**
- Run the agent in exploratory mode against `buggy-shop-web` (real LLM if a key is available, otherwise document how). Produce `BENCHMARK.md`: planted bugs found vs. missed, false positives, steps, cost. Improve prompts and oracles and re-run until it finds most of the planted bugs.
- Error handling everywhere: driver crashes, LLM errors/rate limits (retry with backoff), app crashes mid-run (record a finding, attempt recovery via `reset`).
- Safety rails verified by tests: allowed hosts and the destructive-action guard.
- Polish UI states, accessibility of the dashboard itself, dark mode.

**Phase 9: Docs**
- `README.md`: what it is, screenshots/GIF of the dashboard, a 5-minute quick start (web), the Android emulator + Appium setup guide, config reference, test case format reference, the CLI reference, and the "iOS roadmap" section explaining what's needed (macOS runner, Xcode, WebDriverAgent, filling in `ios.py`).
- `docs/architecture.md` with a diagram (Mermaid).
- `configs/example-web.yaml`, `configs/example-android.yaml`.

## 9. Definition of Done
All of these must be true. Verify each one yourself before stopping:
- [ ] `make dev` starts API + dashboard with no errors. `qa doctor` reports the environment clearly.
- [ ] From the dashboard I can create a web app config pointing at the demo app, start an exploratory run, watch it live, and get findings and a polished HTML report.
- [ ] I can write a YAML test case in the dashboard, run it, and see per-step pass/fail with screenshots.
- [ ] A hybrid run (`explore_after`) works.
- [ ] The Android driver is fully implemented, unit-tested on fixtures, and documented. If an emulator is available, an end-to-end run works on a sample APK.
- [ ] The iOS stub exists, the platform is selectable-but-disabled in the UI, and the roadmap is documented.
- [ ] The same run works from the CLI with CI-friendly exit codes.
- [ ] Findings triage (confirm/dismiss/fixed) works, and dismissed findings are fed into future runs.
- [ ] All four report types export to HTML, Markdown and PDF.
- [ ] Safety rails are implemented and tested.
- [ ] Lint, type checks and all tests pass. CI workflow is green locally (`act` optional).
- [ ] `BENCHMARK.md` exists with results against the planted bugs.
- [ ] `PROGRESS.md` is fully checked, with any "Needs manual verification" items listed clearly with instructions.

When everything is done, print a short final summary: what was built, how to start it, benchmark results, and anything I need to verify manually.
