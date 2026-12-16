# QA Agent — Progress

Re-read this file, `DECISIONS.md` and `SPEC.md` after any restart, then continue from the first unchecked item.

## Phase 1: Foundation and demo app
- [x] Repo scaffold (backend uv project, dirs from SPEC §3; frontend Vite project created in Phase 6)
- [x] Tooling: ruff, mypy, pytest config
- [x] PROGRESS.md, CLAUDE.md, DECISIONS.md
- [x] Makefile (`make dev`, `make test`, `make lint`, …)
- [x] CI workflow (GitHub Actions: lint + test)
- [x] demo-apps/buggy-shop-web with ≥12 planted bugs + PLANTED_BUGS.md
- [x] Smoke test for demo app
- [x] Commit

## Phase 2: Drivers
- [x] `Driver` protocol, `UIElement`, `Observation`, `Action` union, capabilities
- [x] Playwright `WebDriver`: normalized tree, stability waits, console + network capture, video + HAR
- [x] `AndroidDriver` (Appium/UIAutomator2): XML → normalized tree, logcat, screen recording
- [x] Android unit tests on recorded XML fixtures
- [x] `IOSDriver` stub
- [x] Web driver integration tests against the demo app
- [x] Commit

## Phase 3: Agent core + exploratory mode
- [x] `LLMClient` interface, Anthropic client (retry/backoff), scripted mock, heuristic mock
- [x] Prompts + tool definitions
- [x] Agent loop: budgets, pause/resume/cancel, capability check, step persistence
- [x] App map (fingerprints, transitions, coverage) persisted per app
- [x] Attack library + personas
- [x] Oracles: common, web, android
- [x] Findings model, dedupe, repro steps
- [x] Safety: allowed hosts, destructive-action guard, secret redaction
- [x] Tests with mock LLM; real-LLM smoke test (skipped without key)
- [x] Commit

## Phase 4: Scripted mode
- [x] YAML schema + validation
- [x] Scripted runner with per-step results, suites/tags
- [x] `explore_after` hybrid
- [x] Example test cases in `test_cases/demo/`
- [x] Tests
- [x] Commit

## Phase 5: Backend API, DB, CLI
- [x] SQLAlchemy models (users, apps, runs, steps, findings, test_cases, suites, reports, app_maps)
- [x] Alembic migrations
- [x] REST routers + WebSocket live stream
- [x] Background runner with concurrency limit
- [x] CLI (apps, run, report, findings, serve, doctor) + CI exit codes
- [x] Tests
- [x] Commit

## Phase 6: Dashboard
- [x] Vite + React + TS + Tailwind + shadcn-style components, TanStack Query, Router
- [x] Pages: Overview, Apps, New Run, Live Run, Run detail, Findings, Test Cases, Reports, Settings
- [x] Component tests (vitest)
- [x] Playwright e2e: create app → start run (mock LLM) → live steps → findings → report
- [x] Commit

## Phase 7: Reports and exports
- [x] QA Bug, Test Execution, Accessibility Audit, Release Readiness reports
- [x] HTML (self-contained), Markdown, PDF
- [x] Exporters: Markdown bug report, GitHub Issues; Jira/Linear/Slack stubs
- [x] Tests
- [x] Commit

## Phase 8: Hardening + benchmark
- [x] Benchmark run against buggy-shop-web, BENCHMARK.md
- [x] Error handling: driver crash, LLM retry/backoff, app crash recovery (LLM retry/backoff in `AnthropicLLM`; driver crash recovery/reset+restart in agent loop; Android crash/ANR oracles trigger reset)
- [x] Safety-rail tests
- [x] UI polish baseline: dark mode, shared loading/empty/error states, skip link, route error boundary
- [x] Commit

## Phase 9: Docs
- [x] README.md (quick start, Android setup, config ref, test case ref, CLI ref, iOS roadmap)
- [x] docs/architecture.md (Mermaid)
- [x] configs/example-web.yaml, configs/example-android.yaml
- [x] Commit

## Phase 10: Local desktop app (free, no hosting)
- [x] `qa desktop` (default `--window`): server thread + pywebview window; `qa-agent.bat`, `make desktop`
- [x] Loopback token bypass (`is_trusted_local`, `QA_AGENT_TOKEN_LOCAL_BYPASS`) so the dashboard never asks for a token locally
- [x] AI model key entered in the app (Settings), stored in `data/settings.json`, masked as a hint
- [x] Test logins per app (`credentials` table + migration 0002): email/username/phone, password/one-time code/TOTP, login or create-account-per-run patterns; values never returned by the API, never sent to the model
- [x] Dashboard: Logins sheet on app cards, login count per app, README + architecture docs
- [x] Verified: backend 86 passed/1 skipped, ruff+mypy clean; frontend lint/typecheck/24 unit/build; 3 Playwright e2e specs (incl. `logins.spec.ts`); live smoke test of credential CRUD on the real data dir (no secret or identifier leaks, cascade delete on app removal)
- [x] Commit

## Definition of Done verification
- [x] `make dev` starts API + dashboard; `qa doctor` reports clearly
- [x] Dashboard: create app -> exploratory run -> live -> findings -> HTML report (verified by frontend Playwright e2e)
- [x] YAML test case in dashboard -> run -> per-step pass/fail with screenshots (verified by frontend Playwright e2e)
- [x] Hybrid run works (scripted + explore_after supported; covered by backend tests)
- [x] Android driver implemented, fixture-tested, documented (real emulator/Appium e2e still manual)
- [x] iOS stub, disabled in UI, roadmap documented
- [x] CLI run with CI exit codes
- [x] Triage works; dismissed findings fed into future runs
- [x] All 4 report types → HTML, MD, PDF
- [x] Safety rails implemented + tested
- [x] Lint, types, unit tests, frontend build, and frontend Playwright e2e pass
- [x] BENCHMARK.md
- [ ] PROGRESS.md fully checked

## Needs manual verification
- **LLM benchmark:** no `ANTHROPIC_API_KEY` on the build machine. Run `ANTHROPIC_API_KEY=… make benchmark` and paste the results into BENCHMARK.md.
- **Android end-to-end:** no emulator/Appium on the build machine. The driver is unit-tested on recorded UIAutomator XML with a fake Appium session. To verify: start an emulator, `appium`, edit `configs/example-android.yaml`, `qa run --app configs/example-android.yaml --platform android --max-steps 20`.
- **Docker:** `docker compose up --build` was not run on the build machine.
