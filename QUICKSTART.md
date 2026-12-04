# QA Agent: Quick Start

QA Agent explores a web or Android app like a human tester: it taps, types, tries to break things, and writes up the bugs with evidence.

> ⚠️ Use it only against staging or test environments, with test accounts. It really clicks, types and submits forms.

All commands run from the repo root unless a step says otherwise. They work in Git Bash or PowerShell.

---

## 1. Install (once)

Requirements: [uv](https://docs.astral.sh/uv/) and Node.js 20 or newer. `uv` installs Python for you.

```bash
make install
```

If `make` is not found, open a new terminal. Otherwise run the steps by hand:

```bash
cd backend && uv sync && uv run playwright install chromium && cd ..
cd frontend && npm install && cd ..
```

Create your settings file:

```bash
cp .env.example .env
```

`.env` already contains the demo shop login (`QA_DEMO_USER` / `QA_DEMO_PASSWORD`). You can also add a Claude key:

```
ANTHROPIC_API_KEY=sk-ant-...
```

- **No key:** runs use the offline explorer. It finds crashes, HTTP errors, broken links and images, and accessibility issues, but it cannot judge things like "this error message is wrong".
- **With a key:** Claude drives the exploration and makes those judgments.

Check the environment:

```bash
cd backend && uv run qa doctor
```

You want ✓ for Python, Database and Playwright Chromium. Appium, adb and iOS warnings only matter for mobile.

---

## 2. Start it

```bash
make dev
```

If `make` is not available: `uv run --project backend python scripts/dev.py`

| What | URL |
|---|---|
| Dashboard | http://127.0.0.1:5173 |
| API docs | http://127.0.0.1:8000/docs |
| Demo shop (15 planted bugs) | http://127.0.0.1:8765 |

Press Ctrl+C to stop all three.

---

## 3. First run (dashboard)

1. **Apps → New app**
   - Name: `Buggy Shop`
   - Base URL: `http://127.0.0.1:8765`
   - Start path: `/login.html`
   - Test account: username env var `QA_DEMO_USER`, password env var `QA_DEMO_PASSWORD`
   - Destructive keywords: `delete, deactivate`
2. **New run** → choose the app → **Web** → **Exploratory**
   - Charter: *"Explore the shop as a new user and try to break the cart"*
   - Budget: e.g. 40 steps
   - Click **Start**
3. **Watch it live:**
   - The screenshot highlights the element the agent is about to touch.
   - The timeline shows each step with its reasoning.
   - Findings appear as they are detected.
   - The budget bars and the app map update as it goes.
   - Use **Pause**, **Resume** or **Stop** at any time.
   - If the agent wants to press something destructive, it asks you to **Approve** or **Deny**.
4. **When it finishes:**
   - **Findings:** triage each one as Confirm, Dismiss or Mark fixed. Dismissed findings are not reported again for that app.
   - **Reports:** choose Bug report, Test execution, Accessibility audit or Release readiness, as HTML, Markdown or PDF.

### Scripted tests

Go to **Test cases**. The demo cases in `test_cases/demo/` are listed there. You can also write your own:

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
explore_after: 10   # optional: explore 10 more steps from where the test ends
```

Click **Run this case** to see pass, fail or blocked for every step, with screenshots.

---

## 4. Command line / CI

The demo shop must be running (`make dev`, or just `make demo`). From `backend/`:

```bash
uv run qa apps add --file ../configs/example-web.yaml
uv run qa apps list

# Exploratory run; --headless means it never pauses for approvals
uv run qa run --app "Buggy Shop (demo)" --mode explore --max-steps 40 --headless --report bug:html

# Scripted run (TC-020 fails on purpose: it hits planted bug BUG-08)
uv run qa run --app "Buggy Shop (demo)" --mode scripted --cases "../test_cases/demo/*.yaml" --headless

uv run qa findings list --severity major+
uv run qa report <run-id> --type release --format pdf
```

Exit codes:

| Code | Meaning |
|---|---|
| `0` | Everything passed |
| `1` | A test case failed, or a finding is at or above `--fail-on` (default `major`) |
| `2` | The run itself errored |
| `3` | Usage error (bad command or option) |

CLI runs also appear in the dashboard.

---

## 5. Tests and benchmark

```bash
make lint        # ruff + mypy + eslint + tsc
make test        # pytest + vitest
make e2e         # dashboard end-to-end tests (starts its own servers)
make benchmark   # agent vs. the 15 planted bugs, see BENCHMARK.md
```

---

## 6. Android (optional)

1. Start an Android emulator. `adb devices` should list it.
2. Install and start Appium:

   ```bash
   npm i -g appium
   appium driver install uiautomator2
   appium
   ```

3. Edit `configs/example-android.yaml` (APK path, package, activity), then run:

   ```bash
   uv run qa run --app ../configs/example-android.yaml --platform android --max-steps 20
   ```

iOS is planned but not implemented yet. It shows as "coming soon" in the dashboard.

---

## Troubleshooting

| Problem | Fix |
|---|---|
| `make: command not found` | Open a new terminal, or use the `uv run …` commands shown above |
| Port 5173, 8000 or 8765 already in use | Stop the old process, or run `DEV_NO_DEMO=1 make dev` if the shop is already running |
| "Could not launch chromium" | `cd backend && uv run playwright install chromium` |
| Runs say "offline heuristic mode" | No `ANTHROPIC_API_KEY` is set. Add it to `.env` |
| Agent can't log in | Check that the env-var names in the app's test account exist in `.env` |
| Dashboard shows "localhost refused" | Use `127.0.0.1` instead of `localhost` |

More detail: `CLAUDE.md` (commands and architecture), `DECISIONS.md` (design choices), `BENCHMARK.md` (results).
