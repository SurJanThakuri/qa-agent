# Bug reporting and evidence

Everything here comes from files and output of a real run. If there is no run id, there is nothing to report.

## 1. Collect

From `<qa-agent>/backend`:

```bash
uv run qa findings list --run <run-id>                      # table: severity, title, category, source, status, run, id
uv run qa findings list --run <run-id> --severity major+    # or minor,trivial
uv run qa report <run-id> --type bug --format md             # writes runs/<run-id>/reports/bug-report-<run-id>-<time>.md
```

Report types: `bug` (findings with repro steps), `execution` (scripted case results), `a11y` (accessibility audit), `release` (release readiness). Formats: `html` (self-contained), `md`, `pdf`. `--out <path>` writes elsewhere; use a path inside the user's project or the run folder.

`qa run ... --report bug:md` (repeatable) writes reports automatically and prints their paths.

Each finding has: title, severity (`critical`, `major`, `minor`, `trivial`), category, source (`deterministic` or `llm-judgment`), confidence, expected vs actual, URL or screen, repro steps, and evidence (screenshot path relative to the run folder, log excerpt, failing request, element).

## 2. Look at the evidence

- Screenshots: `<qa-agent>/runs/<run-id>/steps/NNNN.png`; the finding's step index tells you which one.
- Network (web): `network.har`. Steps and actions: `steps.jsonl`. Video (web): `video/`.
- Open a screenshot only if you can view images, and describe only what is visible. Never invent what a screenshot shows.

## 3. Summarize for the user

Lead with counts by severity, then one entry per finding, most severe first:

```markdown
### [major] Checkout total ignores coupon
- Where: /cart.html (step 14)
- Expected: total $17.10 after SAVE10
- Actual: total stays $19.00
- Repro: 1. Log in as the test user 2. Add product 1 to cart 3. Open /cart.html 4. Enter "SAVE10" 5. Click Apply
- Evidence: runs/<run-id>/steps/0014.png
- Source: llm-judgment, confidence 0.82
```

Rules:
- Copy titles, steps and values from the report; don't reword them into something they don't say.
- Mark `llm-judgment` findings with confidence below 0.6 as "needs human review".
- Say how the run ended (completed, budget reached, error) and what was not covered.
- No findings is a valid result: say "no findings in N steps", not "the app has no bugs".
- Reports are already redacted, but check before pasting anything into a public place, and never add secret values.

## 4. Exporting (approval required)

Sending findings to GitHub Issues is done from the dashboard or the API (`POST /api/findings/{id}/export/github`, needs `QA_AGENT_GITHUB_TOKEN` and `QA_AGENT_GITHUB_REPO` set by the user). Jira, Linear and Slack exporters are stubs that only show the payload. Never export without the user's explicit yes; it publishes their app's data.

## 5. Triage

Findings start as `new`. Triage (confirm, dismiss, mark fixed) happens in the dashboard. Dismissed findings are suppressed in later runs of the same app.
