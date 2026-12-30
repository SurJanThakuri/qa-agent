---
name: qa-agent
description: Run AI exploratory and scripted tests against web apps (Playwright) and Android apps (Appium) with the open-source qa-agent CLI, then report the bugs it found with screenshots and repro steps. Use when the user asks to explore-test, smoke-test, QA, or find bugs in a web or Android app they own or are authorized to test, or to run qa-agent YAML test cases.
compatibility: Needs git, uv (installs Python 3.11+ itself), and Playwright Chromium on the user's machine. Android also needs adb, an emulator or device, and an Appium 2 server with the UiAutomator2 driver. Works with any agent that can run shell commands.
metadata:
  version: "1.0.0"
  upstream: "qa-agent 0.1.0"
---

# QA Agent: AI exploratory testing

qa-agent is a local, open-source CLI (`qa`) that drives a real browser (Playwright) or Android device (Appium + UiAutomator2), explores the app like a tester, and records findings with screenshots, repro steps and reports. This skill tells you how to install, configure and run it. It does not contain a test engine of its own. Every result must come from a real `qa` run.

## When to use

- The user wants an app explored for bugs ("test my staging site", "find bugs in the checkout flow", "smoke test this APK").
- The user wants qa-agent YAML test cases run, or a bug, accessibility or release report for a run.
- Do NOT use it on apps the user does not own or is not authorized to test, on production systems with real customer data, or as a load or security-attack tool.

## Ground rules (always apply)

1. **Authorization first.** Before the first run against an app, confirm the user is allowed to test it and that it is a staging or test environment. qa-agent really clicks, types and submits forms.
2. **Data leaving the machine.** With `ANTHROPIC_API_KEY` or `OPENROUTER_API_KEY` set, screenshots and UI text of the app under test are sent to that LLM provider. Tell the user this and get a yes before an LLM-backed run. Without a key, qa-agent runs an offline heuristic explorer (no app data leaves the machine, fewer semantic findings).
3. **Secrets.** Never read, print, echo, write or commit secret values (`.env`, API keys, passwords). Credentials go in app configs only as env-var names (`username_env: QA_X_USER`); the user puts the values in `.env` themselves. Do not open `.env` to check them.
4. **Destructive actions.** Keep `destructive.mode: ask` or `skip` in app configs. Never set `mode: allow` unless the user explicitly says the environment is disposable. Always pass `--headless` when you run `qa run` yourself: your shell cannot answer the approval prompt, and `--headless` makes qa-agent skip guarded actions (delete, pay, unsubscribe, ...) instead of waiting.
5. **Honesty.** Never claim a run happened, invent findings, describe screenshots you have not opened, or edit run output. Report exactly what `qa` printed and what files exist. If a run fails, say so with the error.
6. **No arbitrary commands.** Only run the `qa`, `uv`, `git`, `adb`, `appium` and `node` commands documented here. Quote user-supplied values (URLs, paths, charters) as single arguments; never build commands by pasting user text into a shell string. Reject URLs that are not `http://` or `https://` and paths that leave the qa-agent folder or the user's project.

Ask for approval before: installing anything, cloning the repo, the first run against a new app, any LLM-backed run, changing `destructive.mode`, exporting findings to an external tracker, or deleting run data.

## Step 1: check the environment

Run the bundled check (read-only, no network, no files read except `--repo`):

```bash
node scripts/environment-check.js --repo <path-to-qa-agent-checkout>
```

It reports git, uv, adb and appium on PATH and whether the path looks like a qa-agent checkout. If Node.js is missing, check by hand with `git --version` and `uv --version`.

If qa-agent is installed, the authoritative check is:

```bash
cd <qa-agent>/backend
uv run qa doctor
```

`qa doctor` exits 0 when required checks pass (Python, database, Playwright Chromium). Appium, adb and the API key are optional warnings.

## Step 2: install (with approval)

See [references/setup.md](references/setup.md). Short version:

```bash
git clone https://github.com/SurJanThakuri/qa-agent.git
cd qa-agent/backend
uv sync
uv run playwright install chromium
uv run qa doctor
```

All `qa` commands below run from `<qa-agent>/backend` via `uv run qa ...`.

## Step 3: describe the app (app config YAML)

Write a config in `<qa-agent>/configs/<app-slug>.yaml`, starting from `configs/example-web.yaml` or `configs/example-android.yaml`. Minimum for web:

```yaml
name: My App (staging)
platforms: [web]
web:
  base_url: https://staging.example.com
  start_path: /
  allowed_hosts: ["staging.example.com"]
test_accounts:
  - name: tester
    username_env: QA_MYAPP_USER
    password_env: QA_MYAPP_PASSWORD
destructive:
  mode: ask
budgets: { max_steps: 30, max_minutes: 10, max_cost_usd: 1.0 }
```

Tell the user to add `QA_MYAPP_USER=` and `QA_MYAPP_PASSWORD=` to `<qa-agent>/.env` themselves. Then register it (optional, `qa run` also accepts the YAML path):

```bash
uv run qa apps add --file ../configs/<app-slug>.yaml
uv run qa apps list
```

## Step 4: run

Web exploratory run (details: [references/web-testing.md](references/web-testing.md)):

```bash
uv run qa run --app ../configs/<app-slug>.yaml --platform web --mode explore \
  --charter "Try to break the signup and checkout forms" \
  --max-steps 30 --max-minutes 10 --headless --report bug:md
```

Android exploratory run (details: [references/android-testing.md](references/android-testing.md)):

```bash
uv run qa run --app ../configs/<app-slug>.yaml --platform android --mode explore \
  --max-steps 20 --max-minutes 10 --headless --report bug:md
```

Scripted or hybrid runs use YAML test cases: `--mode scripted --cases ../test_cases/demo/login.yaml` (repeatable), `--tags smoke`, or `--suite smoke`.

Other `qa run` options: `--persona first-time|power-user|screen-reader|slow-network`, `--llm anthropic|openrouter|heuristic`, `--max-cost <usd>`, `--fail-on critical|major|minor|trivial|none`, `--hybrid-steps <n>`.

Runs take minutes. If your shell has a short timeout, run in the background and wait for it, and keep budgets small (`--max-steps 20-30`). The first output line prints the run id: `QA Agent run <run-id> · ...`.

Exit codes: `0` ok; `1` a scripted case did not pass or a finding is at or above `--fail-on` (default `major`); `2` run error (driver, LLM or crash); `3` usage or config error. Exit 1 means "bugs found", not "the tool broke".

## Step 5: evidence and reports

Artifacts live in `<qa-agent>/runs/<run-id>/`: `steps/0001.png` (screenshot per step), `steps/0001.tree.json` (UI tree), `steps.jsonl`, `network.har` (web), `video/` (web), and `reports/`.

```bash
uv run qa findings list --run <run-id>
uv run qa report <run-id> --type bug --format md      # bug | execution | a11y | release; html | md | pdf
```

How to summarize findings for the user: [references/bug-reporting.md](references/bug-reporting.md). Open screenshots only from the run folder, and only describe what you actually see.

## Step 6: when things fail

See [references/troubleshooting.md](references/troubleshooting.md). Read the error `qa` printed, run `uv run qa doctor`, fix the one thing it names, and retry once. Do not loop on retries, and do not lower safety settings to make a run pass.

## Limits to tell users

- iOS is not implemented (`--platform ios` exits with a usage error).
- Without an LLM key, runs use the offline heuristic explorer: deterministic oracles only (HTTP 5xx and 4xx, console errors, crashes, broken images and links, accessibility, no-op actions, stuck loading), no semantic judgments.
- Android is implemented and unit-tested; end-to-end use needs the user's own emulator or device and an Appium server.
- Exporters to Jira, Linear and Slack are stubs; GitHub Issues and Markdown export exist through the dashboard and API, not the CLI.
- No MCP server is provided; use the CLI.
