# Benchmark: QA Agent vs. buggy-shop-web

The demo shop (`demo-apps/buggy-shop-web`) has 15 planted bugs (see `PLANTED_BUGS.md`). The benchmark runs the agent
in **exploratory mode** with the default charter, no hints about the bugs, and scores every finding against the
planted bugs using the regex rules in `demo-apps/buggy-shop-web/planted_bugs.json`.

```bash
make benchmark                                                    # uses Claude if ANTHROPIC_API_KEY is set, else offline
uv run --project backend python scripts/benchmark.py --llm heuristic --steps 80
ANTHROPIC_API_KEY=… uv run --project backend python scripts/benchmark.py --llm anthropic --steps 80 --max-cost 3
```

Each run writes `runs/benchmark/<timestamp>/` (step log, screenshots, UI trees, `results.json`, `results.md`).

## Results

| Mode | Model | Planted bugs found | Findings not matching a planted bug | Steps | Time | Est. cost |
|---|---|---|---|---|---|---|
| Offline heuristic explorer | — (no API key on this machine) | **13 / 15** | 0 | 80 | 1.3 min | $0.00 |
| Claude (LLM) | `claude-opus-5-5`, effort `low` | not run — no `ANTHROPIC_API_KEY` available here | – | – | – | – |

**Needs manual verification:** the LLM run. Run the third command above with a key; expected cost with the default
budget is roughly $1–3 (80 steps, screenshots only when the UI changed, cached system prompt). Paste its
`results.md` below.

### Latest offline run (2026-12-04)

#### heuristic (heuristic) — 13/15 planted bugs found

Steps 80 · 1.28 min · est. cost $0.00 · screens 11 · 15 findings (0 not matching a planted bug) · stop: step budget reached (80)

| Bug | Description | Found | Matching finding(s) |
|---|---|---|---|
| BUG-01 | Wrong validation message for empty password | ❌ |  |
| BUG-02 | Long product name overflows card | ✅ | Text overflows its container: "Ultra-Premium Extra-Comfortable Ergonom |
| BUG-03 | Slow recommendations endpoint / stuck spinner | ✅ | Slow request: GET /api/recommendations took 8.0s; Loading indicator stuck for 6s: Loading recommendations |
| BUG-04 | Console TypeError on product page | ✅ | Uncaught JavaScript error: Cannot read properties of undefined (readin |
| BUG-05 | Broken image for Wireless Mouse | ✅ | Broken image: /img/mouse-missing.png (404) |
| BUG-06 | Save for later does nothing | ✅ | Button 'Save for later' does nothing |
| BUG-07 | Negative quantity accepted | ✅ | Negative amount displayed: "-$76.00" |
| BUG-08 | Total not updated after quantity change | ❌ |  |
| BUG-09 | Coupon WELCOME returns 500 | ✅ | Server error: POST /api/coupon → 500 |
| BUG-10 | Checkout with empty ZIP: 400 + uncaught error | ✅ | Uncaught JavaScript error: Cannot read properties of undefined (readin |
| BUG-11 | Order confirmation is a dead end | ✅ | Dead end: no navigation or actions on 'Order placed' |
| BUG-12 | Phone input has no label | ✅ | Accessibility: Form elements must have labels |
| BUG-13 | Emoji in profile name -> 500 | ✅ | Raw 'undefined' shown to the user: "Error 500: undefined"; Server error: POST /api/profile → 500 |
| BUG-14 | Low contrast footer | ✅ | Accessibility: Elements must meet minimum color contrast ratio thresho |
| BUG-15 | Terms link 404 | ✅ | Accessibility: Elements must meet minimum color contrast ratio thresho; Broken link: 'Terms' → /terms.html (404) |

Findings not matching a planted bug:

- [//] (none)

### What the two misses need

- **BUG-01** (wrong validation message for an empty password) and **BUG-08** (order total not updated after a quantity
  change) are only detectable by *understanding* the screen: the message text is well-formed and the total is a valid
  number. These are exactly the `llm-judgment` findings the real model is prompted for ("wrong or misleading messages,
  incorrect calculations, state that does not update"). The offline explorer reaches both screens and performs the
  triggering actions (empty-password submit; quantity change) — the step log shows it — but has no semantic oracle.
- Scripted mode does catch BUG-08 deterministically when the expectation is written down: `test_cases/demo/cart_quantity.yaml`
  (TC-020) fails with evidence `Not found on screen: 'Total: $38.00'`.

## Iterations (what changed between runs)

| Run | Found | Change that made the difference |
|---|---|---|
| 1 | 11 / 15 | Baseline: coverage-guided explorer + deterministic oracles. |
| 2 | 12 / 15 | Attack payloads are now ordered by field type and interleaved (coupon fields try `WELCOME` first, names try emoji first) instead of every field starting with the 300-char string → BUG-09 found. Page-level oracles (axe, dead end, overflow, link check) are skipped on the server's own 404/500 pages → 4 noisy findings about `/terms.html` disappeared. |
| 3 | 13 / 15 | Fixed a defect in the **demo app** itself: `profile.html` used the global `name`, which browsers resolve to `window.name`, so BUG-13 could never be triggered. With the planted bug reachable, it is found by two oracles (HTTP 500 + raw `undefined` text). |

Earlier, during development, the stuck-loading oracle was changed to measure time per *visit* of a screen (it used to
accumulate across visits and would have produced inflated durations), and the explorer now waits once on screens with
a visible loading indicator — that is what surfaces BUG-03 (spinner stuck ~6 s, request took 8 s).

## False positives

0 of 15 findings in the latest offline run did not correspond to a planted bug. Some planted bugs are reported by more
than one oracle (for example BUG-15 by the broken-link check, and the footer contrast finding also mentions the Terms
link), and the scorer counts a bug as found if any finding matches it.
