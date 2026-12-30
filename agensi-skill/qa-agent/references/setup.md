# Setup

Ask the user before installing anything or cloning. Each step below changes their machine.

## Prerequisites

| Need | Why | Check |
|-|-|-|
| git | clone the repo | `git --version` |
| uv | installs Python 3.11+ and the backend's packages | `uv --version` |
| Playwright Chromium | web testing | `uv run qa doctor` (after install) |
| Node.js 18+ (optional) | the skill's `scripts/environment-check.js`; Appium; the dashboard | `node --version` |
| adb + emulator or device, Appium 2 + UiAutomator2 | Android only | `adb devices`, `appium --version` |
| Anthropic or OpenRouter API key (optional) | semantic bug judgments; without it the offline heuristic explorer runs | `uv run qa doctor` |

Installing uv, if missing (the user runs it, or approves it):

- macOS: `brew install uv`
- Linux or any OS with pipx: `pipx install uv` (other options: https://docs.astral.sh/uv/getting-started/installation/)
- Windows: `winget install --id=astral-sh.uv -e`

## Install qa-agent

```bash
git clone https://github.com/SurJanThakuri/qa-agent.git
cd qa-agent/backend
uv sync                              # creates backend/.venv, installs Python if needed
uv run playwright install chromium   # downloads the browser (~150 MB)
uv run qa doctor                     # must end with "Ready."
```

`qa` commands are run from `qa-agent/backend` as `uv run qa ...`. Paths like `../configs/x.yaml` are relative to that folder. `qa run` also finds `configs/...` and `test_cases/...` relative to the repo root.

If the user already has a checkout, ask for its path instead of cloning again, and update only with their approval (`git pull`).

## Configuration

Settings come from environment variables with the `QA_AGENT_` prefix, or from `qa-agent/.env` (template: `.env.example`). The user edits `.env`; you do not read or write it.

| Variable | Default | Meaning |
|-|-|-|
| `ANTHROPIC_API_KEY` | empty | Anthropic key; enables LLM-backed runs |
| `OPENROUTER_API_KEY` | empty | OpenRouter key, used if no Anthropic key |
| `QA_AGENT_LLM` | `auto` | `auto`, `anthropic`, `openrouter`, `heuristic` |
| `QA_AGENT_MODEL` | `claude-opus-5-5` | Anthropic model |
| `QA_AGENT_EFFORT` | `low` | `low` to `max` |
| `QA_AGENT_FAIL_ON_SEVERITY` | `major` | default for `--fail-on` |
| `QA_AGENT_APPIUM_URL` | `http://127.0.0.1:4723` | Appium server |
| `QA_AGENT_DEFAULT_MAX_STEPS` / `_MAX_MINUTES` / `_MAX_COST_USD` | 60 / 15 / 2.0 | run budgets |

Test-account values are referenced by name from app configs (`username_env: QA_MYAPP_USER`) and set by the user in `.env`. qa-agent substitutes them only when typing and redacts them from logs, steps, findings and reports.

Local data: SQLite database in `qa-agent/data/`, run artifacts in `qa-agent/runs/`. Nothing is uploaded except calls to the LLM provider the user configured.

## Optional: dashboard

The repo also has a React dashboard (live run view, triage, reports). It needs Node.js 20+ and `npm install` in `qa-agent/frontend`; see the repo README. `uv run qa serve` serves the API on http://127.0.0.1:8000, plus the dashboard if `frontend/dist` has been built. The CLI workflow in this skill does not need it.

## Try it on the bundled demo (safe practice target)

The repo ships a deliberately buggy demo shop. Its login comes from `qa-agent/.env`, which a fresh clone does not have. If that file does not exist yet, the user creates it from the template (never overwrite an existing `.env`):

- macOS/Linux: `cp -n .env.example .env`
- Windows PowerShell: `if (-not (Test-Path .env)) { Copy-Item .env.example .env }`

Without it the run cannot sign in: it stays on the login page and its findings are not meaningful.

Start the shop in one terminal:

```bash
cd qa-agent
uv run --project backend python demo-apps/buggy-shop-web/server.py --port 8765
```

(`make demo` runs the same thing.) Then, from `qa-agent/backend`:

```bash
uv run qa run --app ../configs/example-web.yaml --platform web --max-steps 20 --headless --report bug:md
```

The demo config logs in with `QA_DEMO_USER` / `QA_DEMO_PASSWORD`, which the template already defines for the demo only.
