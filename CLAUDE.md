# QA Agent — notes for Claude sessions

AI exploratory tester for web (Playwright) and Android (Appium) apps. Spec: `SPEC.md`. Status: `PROGRESS.md`. Choices: `DECISIONS.md`.
On restart: read PROGRESS.md, DECISIONS.md, SPEC.md, continue from the first unchecked item.

## Commands (run from repo root unless noted)
- Install: `make install` (uv sync, playwright chromium, npm install)
- Dev (API :8000 + dashboard :5173 + demo shop :8765): `make dev`
- Demo shop only: `make demo`
- Backend tests: `cd backend && uv run pytest -q` (browser tests need `uv run playwright install chromium`)
- Backend lint/types: `cd backend && uv run ruff check . && uv run ruff format --check . && uv run mypy qa_agent`
- Frontend: `cd frontend && npm run lint && npm run typecheck && npm run test && npm run build && npm run e2e`
- CLI: `cd backend && uv run qa --help` (`qa doctor`, `qa run …`, `qa serve`)
- Migrations: `cd backend && uv run alembic upgrade head` (the API also auto-migrates on startup)
- Windows: `make` is GNU make from winget (`ezwinports.make`); Python only via `uv` (no system python).

## Architecture
- `backend/qa_agent/drivers/` — `Driver` protocol (`base.py`), normalized `UIElement` tree (`ui_tree.py`), `web.py` (Playwright), `android.py` (Appium UIAutomator2), `ios.py` (stub).
- `backend/qa_agent/agent/` — `llm.py` (`LLMClient`: Anthropic, scripted mock, heuristic offline explorer), `loop.py` (observe → oracles → LLM tool call → act → persist), `explorer.py`, `scripted.py` (YAML test cases), `app_map.py`, `attacks.py`, `heuristic.py` (offline explorer), `tools.py`, `prompts/`. Safety rails live in `qa_agent/safety.py`.
- `backend/qa_agent/oracles/` — deterministic + LLM-judgment bug detectors.
- `backend/qa_agent/reporting/` — findings dedupe/repro, HTML/MD/PDF reports, exporters.
- `backend/qa_agent/db/` — SQLAlchemy models + Alembic; `api/` — FastAPI routers + WebSocket; `runner/` — background run manager; `cli.py` — Typer CLI `qa`.
- `frontend/` — React + TS + Vite + Tailwind + shadcn-style UI, TanStack Query, React Router.
- `demo-apps/buggy-shop-web/` — benchmark app with planted bugs (`PLANTED_BUGS.md`). Never fix those bugs.

## Conventions
- Every LLM call goes through `LLMClient`; tests use `ScriptedLLM` / `HeuristicLLM`, never the network.
- Secrets are referenced as `{{env:NAME}}`; never persist raw values (see `qa_agent/safety.py::Redactor`).
- Mark PROGRESS.md boxes only after running the thing and seeing it work. Commit at the end of each phase.
