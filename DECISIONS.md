# Decisions

Ambiguities resolved while building, newest last.

1. **Repo layout.** The Python project (uv, `pyproject.toml`) lives in `backend/`; the demo shop reuses the backend venv (`uv run --project backend …`) so there is a single Python environment.
2. **Demo app stack.** `buggy-shop-web` is a tiny FastAPI server + static multi-page HTML/JS. Multi-page keeps URLs distinct per screen, which makes app-map fingerprints and repro steps readable. Port 8765.
3. **`make` on Windows.** The dev machine had no `make`; GNU make was installed via `winget install ezwinports.make`. Recipes are written to work under both cmd.exe and sh. `make dev` delegates to `scripts/dev.py` (cross-platform process supervisor).
4. **Default model.** `QA_AGENT_MODEL` defaults to `claude-opus-5-5` (current default Claude model) with adaptive thinking and `effort` configurable (`QA_AGENT_EFFORT`, default `low` to keep per-step latency/cost down). Server-side refusal fallbacks are enabled (`fallbacks: "default"`).
5. **Offline LLM mode.** Besides the scripted test mock, there is a `heuristic` LLM client: a rule-based, coverage-guided explorer that speaks the same tool protocol. It is used when `QA_AGENT_LLM=heuristic` (or no API key is present and the user opts in), for the dashboard e2e test, and to benchmark without an API key. It cannot make semantic judgments (e.g. "wrong message"), so its benchmark score is a lower bound.
6. **Secrets.** Credentials are referenced by env-var name. The LLM only ever sees placeholders like `{{env:QA_DEMO_PASSWORD}}`; the driver substitutes the value at act time, and a redactor scrubs known secret values from every persisted string.
7. **PDF.** Rendered with Playwright `page.pdf()` (Chromium is already a dependency) rather than WeasyPrint, which needs GTK on Windows.
8. **Live updates.** WebSocket (`/api/ws/runs/{id}`) with an in-process pub/sub; events are also persisted so a late subscriber gets a replay of earlier steps via REST.
9. **Multi-user readiness.** A `users` table exists and every app/run/test case has `owner_id`. Local mode auto-creates a single `local` user; the API resolves "current user" through one dependency (`get_current_user`) so auth can be added later.
