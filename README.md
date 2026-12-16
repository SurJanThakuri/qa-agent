---
title: QA Agent
emoji: 🧪
colorFrom: indigo
colorTo: blue
sdk: docker
app_port: 7860
pinned: false
---

# QA Agent

AI exploratory tester for web and Android apps. It drives a real browser (Playwright) or Android device (Appium/UIAutomator2), observes the UI like a human tester, tries to break things, and records findings with screenshots, repro steps, and reports.

> **Use only against staging/test environments with test accounts.** The agent really clicks, types, and submits forms. Destructive actions (delete/cancel/unsubscribe/…) are guarded and can require approval.

## What it does

- **Exploratory testing** — give it a goal/charter and a budget; it explores, builds an app map, and looks for bugs.
- **Scripted testing** — run YAML test cases with per-step pass/fail/blocked results and screenshots.
- **Hybrid** — run a scripted case, then keep exploring from the end state (`explore_after`).
- **Oracles** — deterministic checks (HTTP 5xx/resource 4xx, console errors, page crashes, broken images/links, a11y issues, no-op actions, stuck loading) plus LLM judgment for semantic bugs.
- **Reports** — QA bug report, test execution, accessibility audit, release readiness; HTML (self-contained), Markdown, PDF.
- **Exports** — Markdown bug report, GitHub Issues (Jira/Linear/Slack stubs).
- **Safety rails** — host allowlist, destructive-action guard, secret redaction (`{{env:NAME}}` placeholders; raw secrets never persisted).

## Quick start

Requirements: [uv](https://docs.astral.sh/uv/) and Node.js 20+. `uv` installs Python for you.

```bash
make install          # uv sync + playwright chromium + npm install
cp .env.example .env  # optional: ANTHROPIC_API_KEY (or add the key later in Settings)
make dev              # API :8000 + dashboard :5173 + demo shop :8765
```

Windows note: `make` is GNU make (e.g. `winget install ezwinports.make`). If you don't have it, run the steps manually:

```bash
cd backend && uv sync && uv run playwright install chromium
cd frontend && npm install
uv run --project backend python scripts/dev.py
```

Check the environment:

```bash
cd backend && uv run qa doctor
```

Open the dashboard at http://127.0.0.1:5173 (API docs at http://127.0.0.1:8000/docs, demo shop at http://127.0.0.1:8765).

### First run (dashboard)

1. **Apps → New app** — name it, set base URL `http://127.0.0.1:8765`, start path `/login.html`, add a test account (`QA_DEMO_USER` / `QA_DEMO_PASSWORD` from `.env`).
2. **New run** — pick the app, platform **Web**, mode **Exploratory**, set a charter/budget, start.
3. Watch the live view (screenshot, timeline, findings, app map, budget). Pause/Resume/Stop; approve or deny destructive actions when prompted.
4. Triage findings (Confirm / Dismiss / Mark fixed). Dismissed findings are not reported again for that app.
5. Generate a report (Bug / Test execution / Accessibility audit / Release readiness) as HTML, Markdown, or PDF.

## Desktop app (local)

QA Agent is local-first, so it runs as a real desktop app: one process serves the API + built dashboard and opens a native window (WebView2 on Windows), with no browser tab or hosting involved. All work (Playwright browser, agent runs, DB, artifacts) happens on your machine.

```bash
make desktop                              # builds the dashboard, then opens the app window
cd backend && uv run --extra desktop qa desktop
```

- Native window by default; `--browser` opens your default browser instead, `--no-browser` starts the server only.
- Picks a free port automatically (default `127.0.0.1:8000`); `--port 8123` sets a preferred port.
- Everything closes when you close the window (or press Ctrl+C in the terminal).

**Windows one-click:** double-click `qa-agent.bat` in the repo root. First run installs the desktop runtime (`pywebview`) and builds the dashboard, then opens the app window. `qa-agent.bat --browser` opens a browser tab instead. For a desktop icon: right-click `qa-agent.bat` → **Send to → Desktop (create shortcut)**.

**macOS/Linux:** a launcher that runs `uv run --extra desktop --project backend qa desktop` in the repo directory (Linux needs GTK/Qt for the window; `--browser` always works).

Everything stays on your device; no tunnel or hosting is needed for desktop use.

## AI model key (set it in the app)

Open **Settings → AI model key** and paste your Anthropic API key. It is stored locally in `data/settings.json` (git-ignored), shown only as `…last4`, and used for every run; no `.env` edit or restart needed. `Remove` deletes it. Without a key the agent still explores and applies deterministic oracles in offline heuristic mode.

`ANTHROPIC_API_KEY` in the environment/.env still works if you prefer that; the Settings page shows which source is active.

## Test logins (per app)

Apps → **Logins** on an app card stores the credentials the agent should use:

| | |
|---|---|
| **Existing account** | email / username / phone + password, a one-time code, or an authenticator (TOTP) seed |
| **Create a new account each run** | for apps with a sign-up flow — the login value is a pattern and the agent registers the account itself |

Sign-up patterns support `{run}`, `{rand}`, `{ts}`, `{date}` and are expanded for every run, so each run registers a brand-new user (e.g. `qa+{run}@shop.dev`, `+1555{rand}`). Leave the password empty and a random one is generated for that run. With a TOTP seed the current 6-digit code is generated every time the agent types it, so long runs don't hit an expired code.

Values live in the local database, are never returned by the API (only `te***@shop.dev` and a "secret set" flag) and are never sent to the model: it only sees placeholders such as `{{env:QA_CRED_PRIMARY_BUYER_1A2B3C_IDENTIFIER}}` / `_PASSWORD` / `_OTP`, which the driver fills in at typing time and the redactor scrubs from logs and artifacts. Env-var accounts in the app form still work for CI.

## Docker

Runs the API + built dashboard and the demo shop:

```bash
docker compose up --build
# dashboard/API: http://localhost:8000
# demo shop (from inside the container network): http://demo:8765
```

Mounts a named volume at `/data` for the SQLite DB and run artifacts. Pass `ANTHROPIC_API_KEY` via your environment or a `.env` file (see `docker-compose.yml`).

### Split deploy: Vercel (frontend) + Cloudflare Quick Tunnel (backend, free/no card)

Use this when you want the dashboard hosted on Vercel but run the backend on your own machine.

**Backend (your PC):**
1. Set `.env`:
   ```env
   QA_AGENT_API_TOKEN=<long-random-token>
   QA_AGENT_CORS_ORIGINS=https://<your-vercel-app>.vercel.app
   ```
2. Start backend: `docker compose up --build` (or `make dev`)
3. Expose it:
   ```powershell
   winget install --id Cloudflare.cloudflared
   cloudflared tunnel --url http://localhost:8000
   ```
   Copy the `https://....trycloudflare.com` URL.

**Frontend (Vercel):**
1. Import the repo in Vercel.
2. Set **Root Directory** to `frontend`.
3. Build settings are in `frontend/vercel.json` (Vite, `npm run build`, `dist`).
4. (Optional) set env var `VITE_API_BASE=https://....trycloudflare.com`.
5. Deploy.

In the deployed dashboard, open **Settings → Dashboard connection**, set the backend URL (tunnel URL) and the API token. (Quick Tunnels use a random URL each time; update it when restarted.)

### Hugging Face Spaces (Docker, best-effort free)

This repo includes HF Space metadata (`app_port: 7860`) and a Dockerfile that respects `PORT`.

1. Create a new Space → **Docker** → **Blank**.
2. Push/upload this repo to the Space.
3. In Space **Settings → Variables/Secrets**, set:
   - `PORT=7860`
   - `QA_AGENT_API_TOKEN=<long-random-token>` (recommended; Space is public)
   - `ANTHROPIC_API_KEY=<key>` (optional; without it the heuristic/offline mode runs)
4. The app serves the dashboard+API on the Space URL. In Settings, paste the same token into “Dashboard access token”.

Notes: free Spaces have limited RAM/CPU for Playwright and ephemeral disk (DB/runs reset on restart). For reliable always-on use, run the same Docker image on a VM.

## Configuration

Copy `.env.example` to `.env`. Values are read by the backend and CLI.

| Variable | Default | Description |
|---|---|---|
| `ANTHROPIC_API_KEY` | *(empty)* | Claude API key. Without it, use `QA_AGENT_LLM=heuristic` for offline exploration. |
| `QA_AGENT_MODEL` | `claude-opus-5-5` | Anthropic model name. |
| `QA_AGENT_EFFORT` | `low` | Thinking effort: `low`/`medium`/`high`/`xhigh`/`max`. |
| `QA_AGENT_LLM` | `auto` | `auto` (Anthropic if key present, else heuristic), `anthropic`, `heuristic`. |
| `QA_AGENT_DATA_DIR` | `data/` | SQLite DB location. |
| `QA_AGENT_RUNS_DIR` | `runs/` | Run artifacts (screenshots, HAR, reports). |
| `QA_AGENT_FAIL_ON_SEVERITY` | `major` | CLI exit-code threshold (`none` disables). |
| `QA_AGENT_APPIUM_URL` | `http://127.0.0.1:4723` | Appium server URL for Android. |
| `QA_AGENT_GITHUB_TOKEN` | *(empty)* | Token for GitHub Issues export. |
| `QA_AGENT_GITHUB_REPO` | *(empty)* | `owner/repo` for GitHub Issues export. |
| `QA_AGENT_API_TOKEN` | *(empty)* | Optional. When set, `/api` (except `/api/health`) and WebSocket live streams require this token (`X-QA-Agent-Token` / Bearer / `?token=`) — except for direct `127.0.0.1`/`localhost` traffic, so the desktop app never asks. Leave unset for local mode. |
| `QA_AGENT_CORS_ORIGINS` | *(empty)* | Optional comma-separated extra CORS origins. |

Credentials for test accounts are referenced by env-var name in app configs (e.g. `username_env: QA_DEMO_USER`). The agent sees only placeholders like `{{env:QA_DEMO_USER}}`; the driver substitutes values at action time and the redactor scrubs them from persisted data.

If the dashboard is reached from anywhere other than this machine (a tunnel, another device, a hosted Space) and `QA_AGENT_API_TOKEN` is set, it shows a **Connect to the backend** dialog on first load: enter the backend URL (leave empty when the backend serves the dashboard) and the token. It is stored in this browser's `localStorage`. Local `127.0.0.1` access skips the token entirely.

## App config (YAML)

See `configs/example-web.yaml` and `configs/example-android.yaml`. A web app config:

```yaml
name: Buggy Shop (demo)
platforms: [web]
web:
  base_url: http://127.0.0.1:8765
  start_path: /login.html
  allowed_hosts: ["127.0.0.1:8765"]   # base-url host is always allowed
  viewport: { width: 1280, height: 800 }
  browser: chromium
test_accounts:
  - name: shopper
    identifier_kind: email        # email | username | phone (prompt hint)
    username_env: QA_DEMO_USER
    password_env: QA_DEMO_PASSWORD
    otp_env: QA_DEMO_OTP          # optional: one-time / TOTP code placeholder
    mode: login                   # login | signup (signup = create the account during the run)
destructive:
  mode: ask        # ask | skip | allow
  keywords: [delete, deactivate, unsubscribe, transfer]
budgets:
  max_steps: 60
  max_minutes: 15
  max_cost_usd: 2.0
```

## CLI

Run from `backend/` (or prefix with `uv run --project backend`):

```bash
uv run qa doctor                         # environment check
uv run qa apps add --file ../configs/example-web.yaml
uv run qa apps list

# Exploratory run (exits with CI-friendly code)
uv run qa run --app ../configs/example-web.yaml --platform web --max-steps 40

# Scripted run
uv run qa run --app ../configs/example-web.yaml --platform web \
  --case ../test_cases/demo/TC-002-login-invalid.yaml

# Generate a report
uv run qa report --run <run-id> --type bug --format html --out report.html

uv run qa findings list --run <run-id>
uv run qa serve --host 127.0.0.1 --port 8000   # API + built dashboard
```

Exit codes for `qa run`: `0` ok; `1` scripted case did not pass or a (non-dismissed) finding is at/above `--fail-on` (default `major`, `none` disables); `2` run error (driver/LLM/crash); `3` usage/config error.

## Scripted test cases (YAML)

```yaml
id: TC-100
title: Apply coupon at checkout
platforms: [web]
tags: [checkout, smoke]
steps:
  - Log in as the test user
  - Open /product.html?id=1
  - Click "Add to cart"
  - Open /cart.html
  - Enter coupon "SAVE10" into Coupon
  - Click "Apply"
expect:
  - A success message "Coupon applied" is shown
explore_after: 10   # optional: explore N more steps from the end state
```

Example cases live in `test_cases/demo/`. Steps are natural-language instructions the agent executes; `expect` assertions are checked at the end (and can be referenced per-step).

## Android setup

The Android driver is implemented (Appium + UiAutomator2) and unit-tested against recorded UIAutomator XML fixtures. End-to-end verification requires a real emulator/device.

1. Install Android SDK + an emulator (or connect a device) and ensure `adb` is on your PATH.
2. Install Appium and the UiAutomator2 driver:
   ```bash
   npm install -g appium
   appium driver install uiautomator2
   ```
3. Start the emulator and Appium (`appium`).
4. Edit `configs/example-android.yaml` (set `appPackage`/`appActivity` or `app` APK path).
5. Run:
   ```bash
   cd backend
   uv run qa doctor   # should report adb + Appium OK
   uv run qa run --app ../configs/example-android.yaml --platform android --max-steps 20
   ```

## iOS roadmap

iOS is a stub (`IOSDriver`) and is disabled in the UI. Planned direction: Appium + XCUITest driver implementing the same `Driver` protocol (`observe` → normalized `UIElement` tree, `act`, artifacts), with simulator support first. No ETA; contributions welcome once the Driver contract is stable.

## Safety

- **Allowed hosts** — web navigation is restricted to the configured allowlist (base-url host always included).
- **Destructive-action guard** — actions matching destructive keywords (tap/type/navigate) are blocked, skipped, or require approval depending on `destructive.mode`.
- **Secret redaction** — credentials are referenced as `{{env:NAME}}`; values are substituted only at act time and scrubbed from logs, steps, findings, and reports.
- **Local-first** — data stays in a local SQLite DB (`data/`) and run artifacts (`runs/`). Nothing is uploaded except LLM API calls you configure.

## Development

```bash
make lint          # ruff + mypy + eslint + tsc
make test          # pytest + vitest
make e2e           # Playwright dashboard e2e
make ci            # lint + test + build + e2e
make benchmark     # run against the demo shop, writes BENCHMARK.md
```

Project layout:

```
backend/qa_agent/   Python backend (FastAPI, agent, drivers, oracles, reporting, DB)
frontend/           React + TypeScript dashboard (Vite, Tailwind)
demo-apps/          buggy-shop-web benchmark app (planted bugs — do not "fix")
test_cases/         example YAML test cases
configs/            example app configs
docs/               architecture notes
scripts/            dev/benchmark helpers
```

See `SPEC.md` for the full product spec, `PROGRESS.md` for status, `DECISIONS.md` for design decisions, and `BENCHMARK.md` for benchmark results.
