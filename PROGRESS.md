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
- [ ] `LLMClient` interface, Anthropic client (retry/backoff), scripted mock, heuristic mock
- [ ] Prompts + tool definitions
- [ ] Agent loop: budgets, pause/resume/cancel, capability check, step persistence
- [ ] App map (fingerprints, transitions, coverage) persisted per app
- [ ] Attack library + personas
- [ ] Oracles: common, web, android
- [ ] Findings model, dedupe, repro steps
- [ ] Safety: allowed hosts, destructive-action guard, secret redaction
- [ ] Tests with mock LLM; real-LLM smoke test (skipped without key)
- [ ] Commit

## Phase 4: Scripted mode
- [ ] YAML schema + validation
- [ ] Scripted runner with per-step results, suites/tags
- [ ] `explore_after` hybrid
- [ ] Example test cases in `test_cases/demo/`
- [ ] Tests
- [ ] Commit

## Phase 5: Backend API, DB, CLI
- [ ] SQLAlchemy models (users, apps, runs, steps, findings, test_cases, suites, reports, app_maps)
- [ ] Alembic migrations
- [ ] REST routers + WebSocket live stream
- [ ] Background runner with concurrency limit
- [ ] CLI (apps, run, report, findings, serve, doctor) + CI exit codes
- [ ] Tests
- [ ] Commit

## Phase 6: Dashboard
- [ ] Vite + React + TS + Tailwind + shadcn-style components, TanStack Query, Router
- [ ] Pages: Overview, Apps, New Run, Live Run, Run detail, Findings, Test Cases, Reports, Settings
- [ ] Component tests (vitest)
- [ ] Playwright e2e: create app → start run (mock LLM) → live steps → findings → report
- [ ] Commit

## Phase 7: Reports and exports
- [ ] QA Bug, Test Execution, Accessibility Audit, Release Readiness reports
- [ ] HTML (self-contained), Markdown, PDF
- [ ] Exporters: Markdown bug report, GitHub Issues; Jira/Linear/Slack stubs
- [ ] Tests
- [ ] Commit

## Phase 8: Hardening + benchmark
- [ ] Benchmark run against buggy-shop-web, BENCHMARK.md
- [ ] Error handling: driver crash, LLM retry/backoff, app crash recovery
- [ ] Safety-rail tests
- [ ] UI polish: states, a11y, dark mode
- [ ] Commit

## Phase 9: Docs
- [ ] README.md (quick start, Android setup, config ref, test case ref, CLI ref, iOS roadmap)
- [ ] docs/architecture.md (Mermaid)
- [ ] configs/example-web.yaml, configs/example-android.yaml
- [ ] Commit

## Definition of Done verification
- [ ] `make dev` starts API + dashboard; `qa doctor` reports clearly
- [ ] Dashboard: create app → exploratory run → live → findings → HTML report
- [ ] YAML test case in dashboard → run → per-step pass/fail with screenshots
- [ ] Hybrid run works
- [ ] Android driver implemented, fixture-tested, documented
- [ ] iOS stub, disabled in UI, roadmap documented
- [ ] CLI run with CI exit codes
- [ ] Triage works; dismissed findings fed into future runs
- [ ] All 4 report types → HTML, MD, PDF
- [ ] Safety rails implemented + tested
- [ ] Lint, types, all tests pass
- [ ] BENCHMARK.md
- [ ] PROGRESS.md fully checked

## Needs manual verification
(filled in as we go)
