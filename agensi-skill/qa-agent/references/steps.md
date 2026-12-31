# Steps file and options

A steps file is a JSON list. Each step has a `do`, and unknown keys are rejected.

| `do` | Needs | Effect |
|-|-|-|
| `goto` | `path` | open a path or address on the same site |
| `click` | a target | click; add `"times": 3` for rapid clicks |
| `fill` | a target, `value` | replace the text in a field |
| `select` | a target, `value` | choose an option in a drop-down by value or label |
| `check` | a target | tick a checkbox or radio button |
| `press` | `key`, optional target | press a key such as `Enter`, `Tab`, `Escape` |
| `back`, `reload` | | browser Back, or refresh |
| `wait` | `ms` | wait up to 30000 ms; seldom needed, the script already waits for the page to settle |
| `expect_text`, `expect_no_text` | `text` | the page does, or does not, show this exact text |
| `expect_url` | `text` | the address contains this text |

**Target:** either `"css": "#email"` (copy it from `Page now`), or `"role": "button", "name": "Sign in"` (the exact visible name). If several match, add `"nth": 0` for the first.

**Secrets:** `"value": "{{env:QA_PASSWORD}}"`. This works only in `fill`, and only for names that start with `QA_`.

**Approved risky step:** `"confirmed": true` lets a delete, pay or similar click through, and accepts browser dialogs that it opens. Without it, risky clicks are skipped and dialogs are dismissed.

If an action fails, the run stops there, because later steps would act on the wrong screen. A failed `expect_...` step is recorded and the run goes on.

## Command options

| Option | Meaning |
|-|-|
| `--url` | start page (required) |
| `--steps` | the steps file; leave out to only look at the start page |
| `--out` | a new folder for the results; an existing folder is refused |
| `--allow-host` | one more host the browser may open, such as the app's login host (repeatable; ask first) |
| `--mobile` | 390x844 phone-sized screen |
| `--headed` | show the browser window |

## Results folder

- `001.png`, `002.png`, ...: the screen after each step. Step 1 is always opening `--url`.
- `report.md`: problems and steps with screenshots, for people.
- `result.json`: the same data, plus the last page's text and elements.

## What is checked on every page

- **major:** uncaught JavaScript errors, HTTP 5xx, pages that return 4xx, form fields without a label, buttons and links without a name, `undefined`, `NaN` or `[object Object]` in the text
- **minor:** other HTTP 4xx and failed requests, console errors, broken images, missing alt text, title or language, sideways scrolling, requests still loading after 4 seconds, clicks that do nothing
- **info:** dialogs, new tabs, blocked links to other sites

Each problem is listed once, with the step where it first appeared.
