# Troubleshooting

First step for any problem: from `<qa-agent>/backend`, run `uv run qa doctor`. Fix what it marks ✗, using the "→" hint it prints. Retry the failed command once. If it fails again, stop and show the user the error.

| Symptom | Likely cause | Fix |
|-|-|-|
| `uv: command not found` | uv not installed or not on PATH | Install uv (see setup.md), open a new shell |
| `qa: command not found` / `No such command` | not run through uv, or wrong folder | `cd <qa-agent>/backend` and use `uv run qa ...` |
| doctor: "Playwright Chromium ✗ browser not installed" | browser not downloaded | `uv run playwright install chromium` (Linux may also need `uv run playwright install-deps chromium`, which uses sudo: ask first) |
| `App '<x>' not found` (exit 3) | name not registered, or wrong YAML path | `uv run qa apps list`, or pass the YAML path with `--app` |
| `Scripted/hybrid runs need --cases, --tags or --suite` | scripted mode without cases | add `--cases <file>` |
| `No test case files match ...` | wrong glob or path | paths are relative to `backend/`, or to the repo root |
| `Invalid test case ...` | YAML schema error | `uv run qa cases validate <file>` and fix the named field |
| `iOS support is planned but not implemented yet` | `--platform ios` | not available; use web or android |
| Run waits forever at "Approve destructive action" | interactive prompt with no one to answer | stop it (Ctrl+C) and rerun with `--headless` |
| Exit code 1 | bugs found or a case failed | expected; read findings, this is not a tool failure |
| Exit code 2 | driver, LLM or crash error | read the printed error; run doctor |
| Runs stay on the login page | missing or wrong test-account values | ask the user to check the `QA_..._USER` / `_PASSWORD` names in `.env` match the config; don't read `.env` yourself |
| Agent leaves the site or never reaches a page | host not in `allowed_hosts` | add the app's own host(s), nothing else |
| "Offline heuristic mode" printed | no LLM key | fine for deterministic checks; the user can add a key in `.env` for semantic judgments |
| LLM 401/403 | invalid key | the user fixes the key; never print it |
| Run stops early with "budget" | max steps, minutes or cost reached | raise `--max-steps` / `--max-minutes` / `--max-cost` if the user agrees |
| Your shell command timed out | runs take minutes | run in the background, smaller `--max-steps`; the run id is in `runs/` either way |
| doctor: "Appium server not reachable" | Appium not running or wrong URL | user starts `appium`; set `QA_AGENT_APPIUM_URL` if not on 4723 |
| doctor: "adb found, no device/emulator running" | no device | `emulator -avd <name>` or connect a device, then `adb devices` |
| Android session error about package/activity | wrong `package`/`activity` | `adb shell pm list packages | grep <name>`; check the launch activity |
| Port 8000 busy for `qa serve` | another process | `uv run qa serve --port 8001` |
| Database or migration error | old or corrupted local DB | the API auto-migrates; `uv run alembic upgrade head`. Do not delete `data/` without the user's approval |

## Never do these to "fix" a run

- Set `destructive.mode: allow` or widen `allowed_hosts` beyond the app.
- Hard-code credentials in YAML, commands or test cases.
- Edit files in `runs/` or rewrite reports.
- Report a run as passed when it errored.
