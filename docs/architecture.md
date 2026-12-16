# Architecture

## High-level view

```mermaid
flowchart LR
  subgraph Frontend["Dashboard (React/Vite)"]
    UI[Pages + TanStack Query]
    WS[Live run WebSocket]
  end

  subgraph Backend["Backend (FastAPI)"]
    API[REST routers]
    WSS[WS pub/sub]
    Runner[Background runner]
    Agent[Agent loop]
    Oracles[Oracles]
    Report[Reporting/exports]
    DB[(SQLite / SQLAlchemy)]
  end

  subgraph Drivers["Drivers"]
    Web[WebDriver\nPlaywright]
    Android[AndroidDriver\nAppium UIAutomator2]
    IOS[IOSDriver\nstub]
  end

  subgraph Target["Target app"]
    App[Web / Android app]
  end

  LLM[LLMClient\nAnthropic / heuristic / scripted]

  UI <--> API
  WS <--> WSS
  API --> Runner
  Runner --> Agent
  Agent <--> LLM
  Agent <--> Drivers
  Agent --> Oracles
  Agent --> DB
  Runner --> WSS
  Report --> DB
  API --> DB
  Web <--> App
  Android <--> App
```

## Components

### Drivers (`backend/qa_agent/drivers/`)
- **`Driver` protocol** (`base.py`) — the contract every platform implements: `observe() -> Observation`, `act(Action) -> ActionResult`, artifact capture, reset/close.
- **`UIElement` / `Observation` / `Action`** (`ui_tree.py`) — normalized, platform-agnostic UI tree and action union. The agent and oracles only see this model, never raw Playwright/Appium objects.
- **`WebDriver`** (`web.py`) — Playwright (Chromium). Builds a normalized element tree, captures screenshots, console/network logs, HAR, and video; waits for DOM stability before observing.
- **`AndroidDriver`** (`android.py`) — Appium + UiAutomator2. Parses UIAutomator XML into the normalized tree, captures logcat and screen recording.
- **`IOSDriver`** (`ios.py`) — stub; keeps the contract visible for a future XCUITest implementation.

### Agent (`backend/qa_agent/agent/`)
- **`LLMClient`** (`llm.py`) — single interface for all model calls. Implementations: `AnthropicClient` (retry/backoff, prompt caching), `ScriptedLLM` (deterministic tests), `HeuristicLLM` (offline, coverage-guided rule-based explorer). Every LLM call goes through this interface.
- **Agent loop** (`loop.py`) — observe → run oracles → ask LLM for the next tool/action → safety check → act → persist step/finding → repeat until budget/goal/done. Handles pause/resume/cancel and step persistence.
- **Explorer/scripted** (`explorer.py`, `scripted.py`) — exploratory runs and YAML scripted runs (with `explore_after` hybrid).
- **App map** (`app_map.py`) — fingerprints screens/states and records transitions for coverage.
- **Attacks/personas** (`attacks.py`, `heuristic.py`) — input-attack library and persona-driven exploration hints.
- **Safety** (`qa_agent/safety.py`) - allowed-host enforcement, destructive-action guard, and secret redaction. `qa_agent/credentials.py` turns dashboard-entered test logins into `{{env:…}}` placeholders (login or create-account-per-run patterns, password/one-time code/TOTP).

### Oracles (`backend/qa_agent/oracles/`)
Deterministic detectors run on every observation (common/web/android): HTTP 5xx, resource 4xx, console errors, page crashes, broken images/links, missing alt/labels, no-op actions, stuck loading, etc. Findings carry severity, confidence, evidence, and repro steps. LLM judgment is used only where semantics matter.

### Reporting & exports (`backend/qa_agent/reporting/`)
Builds QA bug, test execution, accessibility audit, and release-readiness reports. Renders self-contained HTML (screenshots inlined), Markdown (relative screenshot links), and PDF (Chromium print of the HTML). Exports: Markdown bug report, GitHub Issues; Jira/Linear/Slack stubs.

### Persistence (`backend/qa_agent/db/`, `api/`, `runner/`)
- **SQLAlchemy + Alembic** models for users, apps, runs, steps, findings, test cases, suites, reports, app maps. Local-first SQLite by default.
- **FastAPI** REST routers + WebSocket live stream (`/api/ws/runs/{id}`) with in-process pub/sub; events are also persisted so late subscribers can replay.
- **Runner** (`runner/`) executes runs in the background with a concurrency limit; the dashboard and CLI both drive the same core.

### Frontend (`frontend/`)
React + TypeScript + Vite + Tailwind. TanStack Query for data fetching, React Router for pages. Live run view subscribes to the run WebSocket and renders the screenshot, timeline, findings, app map, and budget.

## Key design decisions

- **Stateless LLM turns.** Each step is a fresh request (stable, prompt-cached system prompt + tools; the user turn carries goal, budget, app map, recent findings, last N steps, and the UI tree — plus the screenshot only when the UI changed). This caps context growth and avoids replaying thinking blocks.
- **Normalized UI tree.** Drivers map platform-specific UI into `UIElement`s so the agent, prompts, oracles, and reports are platform-agnostic.
- **Safety by default.** Secrets are `{{env:NAME}}` placeholders (substituted only at act time, redacted everywhere else). Navigation is host-allowlisted. Destructive actions are guarded.
- **Local-first, multi-user-ready.** A `users` table exists and resources have `owner_id`; local mode uses a single implicit local user resolved through one dependency.
- **Repro from the step log.** Repro steps are derived from persisted actions since the last reset (waits/failures/rejections dropped; redundant pre-navigation taps collapsed).

See `DECISIONS.md` for the full decision log.
