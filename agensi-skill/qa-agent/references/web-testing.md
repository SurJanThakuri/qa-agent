# Web testing (Playwright)

All commands run from `<qa-agent>/backend`.

## 1. Before the run

1. Confirm the target is a staging or test environment the user may test.
2. Validate the URL: it must start with `http://` or `https://`. Put only that app's hosts in `allowed_hosts`; qa-agent never navigates outside them (the base URL host is always allowed).
3. Write or reuse the app config in `<qa-agent>/configs/<app-slug>.yaml`. Use a slug of letters, digits and dashes only.
4. If the app needs a login, add a `test_accounts` entry with env-var names and ask the user to set the values in `<qa-agent>/.env`.
5. Decide the LLM: no key means the offline heuristic explorer; a key means screenshots go to the provider (get the user's yes).

Web config fields (from `configs/example-web.yaml`):

```yaml
web:
  base_url: https://staging.example.com
  start_path: /login
  allowed_hosts: ["staging.example.com", "*.staging.example.com"]
  viewport: { width: 1280, height: 800 }
  browser: chromium            # chromium | firefox | webkit (only chromium is installed by setup)
  stability_quiet_ms: 350
  stability_timeout_ms: 3000
destructive:
  mode: ask                    # ask | skip | allow
  keywords: [delete, pay, purchase, transfer, unsubscribe, deactivate]
budgets: { max_steps: 30, max_minutes: 10, max_cost_usd: 1.0 }
notes: |
  Free text the agent reads, e.g. "Coupon SAVE10 is valid. Orders are fake."
```

## 2. Run

Exploratory, with a charter (what to focus on):

```bash
uv run qa run --app ../configs/<app-slug>.yaml --platform web --mode explore \
  --charter "Explore account settings; try invalid and very long input" \
  --max-steps 30 --max-minutes 10 --headless --report bug:md
```

Personas change how it explores: `--persona first-time`, `power-user`, `screen-reader`, `slow-network`.

Scripted (YAML cases; validate first):

```bash
uv run qa cases validate ../test_cases/demo/login.yaml
uv run qa run --app ../configs/<app-slug>.yaml --platform web --mode scripted \
  --cases ../test_cases/<app-slug>/checkout.yaml --headless --report execution:md
```

Hybrid: `--mode hybrid` runs each case and then explores from its end state (`explore_after` in the case, or `--hybrid-steps 10`).

Test case format:

```yaml
id: TC-100
title: Apply coupon at checkout
platforms: [web]
tags: [checkout, smoke]
steps:
  - Log in as the test user
  - Open /cart.html
  - Enter coupon "SAVE10" into Coupon
  - Click "Apply"
expect:
  - A success message "Coupon applied" is shown
explore_after: 5
```

Suites live in `test_cases/**/suites.yaml` and run with `--suite <name>`; `uv run qa cases sync` loads them.

## 3. What it checks

Deterministic web oracles: network errors (HTTP 5xx, resource 4xx), console errors and page errors, broken images, broken links, text overflow, accessibility (axe-core, with WCAG tags), and performance. Shared oracles: dead ends, stuck loading, no-op actions, error text on the page. With an LLM key it also judges visual and semantic bugs (wrong totals, misleading messages); those findings carry a confidence, and ones below 0.6 are marked "needs review".

## 4. After the run

Read the summary qa-agent printed (status, steps, minutes, cost, findings by severity, report path), then follow [bug-reporting.md](bug-reporting.md). Artifacts: `<qa-agent>/runs/<run-id>/` with `steps/NNNN.png`, `steps.jsonl`, `network.har`, `video/`, `reports/`.
