# Agensi listing: QA Agent – AI Exploratory Testing

Copy each section into the matching field of the Agensi form. Agensi's terms (6.3a) forbid outbound links in buyer-visible text, so nothing below contains a URL.

Version 2.0.0 is self-contained and web-only. It replaces the text, categories and screenshots of the first submission, which promised Android testing, a dashboard and PDF reports.

---

## Name (max 60 chars)

QA Agent – AI Exploratory Testing

## Summary (max 300 chars)

Turn your coding agent into a careful web tester. It explores your site in a real browser, tries to break forms and flows, runs your plain-English test cases, and reports each bug with a screenshot and exact steps to reproduce it. Runs on your computer with Playwright. No extra API key.

## What it does (3-6 items, each starts with a verb)

1. Explores your web app like a real tester and tries to break it
2. Runs your own test cases, written in plain English
3. Checks every page for errors, broken images, missing labels and dead buttons
4. Saves a screenshot after every step so you can see what happened
5. Writes bug reports with severity, screenshots and exact steps to reproduce
6. Skips risky actions like deleting or paying unless you approve them

## Who it's for (optional, up to 4)

- **Solo developers and founders.** Find the obvious bugs before your users do. Try: "Explore signup on my local site and tell me what's broken."
- **QA engineers and testers.** Hand over the repetitive exploring and keep the judgment calls. Try: "Run these five test cases on staging and report what fails."
- **Front-end developers.** Check a change at desktop and phone size before you merge. Try: "Test the new settings page, then again with a phone-sized screen."
- **Teams preparing a release.** Get a quick bug sweep with evidence. Try: "Smoke test the main pages of our staging site."

## Description ("About this skill", Markdown)

**Scripted tests only find what you thought to check.** QA Agent teaches your coding agent to explore a web app the way a good tester does: look at the page, try something a user might do, judge the result, and follow up on anything odd.

**How it works**

You agree on what to test. Your agent then works in short rounds. It picks a few steps, a small included script performs them in a real Chromium browser, and the agent reads the results and screenshots before choosing the next steps.

**What it finds**
- Automatic checks on every page: JavaScript errors, failed requests, broken images, missing labels, dead buttons, slow loading, sideways scrolling, and raw values such as "undefined" shown to users.
- Problems that need judgment: wrong totals, misleading messages, cut-off text, dead ends.

**What you get**
- A bug report with severity, expected and actual result, exact steps, and a screenshot for each bug.
- A steps file that replays the whole session, so you can check your fix.

**Safe by default**
- Your agent asks before installing anything and before testing a new app.
- The browser stays on your site. Links to other sites are blocked.
- Clicks that look like deleting, paying or ordering are skipped until you approve that step.
- Test passwords come from variables you set, and are replaced with a placeholder in results.
- The rules forbid invented results: your agent reports only what a run produced.

**Everything is in the package.** The instructions and the script are all readable text. The only thing it installs is Playwright, from the official Python package registry at a fixed version, together with its Chromium browser.

## Technical details (optional)

- Package: SKILL.md, four short reference guides, one Python script (about 400 lines), and requirements.txt.
- One dependency: playwright 1.66.1 from PyPI.
- The script starts no other programs, uses the network only through the browser, and writes only to a new results folder.

## Compatibility note

Needs Python 3.10 or newer and about 1 GB of disk space for the Chromium browser. Works with agents that can run shell commands and read files. An agent that can view images finds more, because layout bugs show only in screenshots.

## See it in action (700+ chars recommended)

> **Request:** "Explore the demo shop running on my computer and tell me what's broken. Login is in QA_USER and QA_PASSWORD."

**What the agent does:** it looks at the sign-in page, writes a steps file, and runs it: sign in, open a product, add a quantity of -1, apply a coupon, save a profile with an emoji in the name.

**Result** (real output from a demo shop with planted bugs; shortened):

```
15 steps: 5 major, 5 minor, 0 notes; 0 failed, 1 skipped, 0 not run
  12 skipped click "Delete all items"  (risky action ("Delete"): ask the user, ...)
  [major] Uncaught JavaScript error: Cannot read properties of undefined (reading 'length')  (step 5)
  [major] HTTP 500: POST /api/coupon  (step 11)
  [major] Form field has no label  (step 13)
  [major] HTTP 500: POST /api/profile  (step 15)
  [minor] Nothing happens when clicking "Save for later"  (step 6)
```

**From the agent's report:**

- **[major] Saving a profile fails when the name contains an emoji.** Expected: the profile is saved. Actual: the page shows "Error 500: undefined". Steps: sign in, open Profile, enter "Ana 🚀", click Save profile. Evidence: screenshot 015. Found by: automatic check.
- **[major] The cart accepts a quantity of -1 and shows a total of -$19.00.** Expected: quantities below 1 are refused. Steps: sign in, open the Classic Tee, set Quantity to -1, add to cart, open the cart. Evidence: screenshot 011. Found by: my judgment.
- **[minor] A long product name runs out of its card** and makes the page scroll sideways. Evidence: screenshot 004.
- **Not done:** "Delete all items" was skipped as risky. Checkout was not tested.

## Categories (up to 3; the first decides the category page)

1. Testing & Debugging
2. Frontend & Web Apps

(Remove Mobile Development: this version does not test native apps.)

## Tags / use cases

exploratory-testing, qa, playwright, web-testing, bug-reports, accessibility, smoke-testing, test-cases

## Pricing

Free.

## Permissions

- **Requires:** Python 3.10+. Remove uv, Git and Node.js.
- **Optional:** none. Remove Android, adb, Appium and the API keys.
- **Network:** the site you test, plus PyPI and Playwright's download server during setup.
- **File scopes:** `qa-runs/**`, `.qa-venv/**`.
- **Environment variables:** only `QA_...` names that a steps file mentions.
- **Note for buyers:** The skill runs one included Python script that controls a browser. It clicks and types on the site you choose, so use a test environment.

## Limitations (optional, recommended)

- Web only, in Chromium. No native Android or iOS apps.
- Automatic checks catch common faults. The rest depends on your agent's judgment, so review the findings.
- Accessibility checks are basic, not a full audit.
- The risky-action guard recognizes English words only and cannot catch everything.
- Logins with a CAPTCHA or a phone code are not supported.
- Use it only on apps you own or may test, in a test environment.

## FAQ (optional)

**Does it send my app's data anywhere?** The script keeps results on your computer. Your agent reads the page text and screenshots, so they reach the AI provider your agent already uses.

**Will it delete things or place orders?** Clicks that look like that are skipped unless you approve the step. The guard is not perfect, so use a test environment.

**Do I need an API key?** No, apart from what your agent itself needs.

## Logo and screenshots

- Logo: `agensi-skill/logo.png` (unchanged).
- Screenshots: remove the old five and upload the three in `agensi-skill/screenshots/`, in number order. The data and pages come from one real run against a demo shop with planted bugs, laid out as cards.

## Reply to the reviewer / version note

Version 2.0.0 is self-contained. The clone and install steps are gone, and the skill no longer needs any outside repository. It now includes a full exploratory testing procedure and one readable Playwright script. The only dependency is playwright 1.66.1 from PyPI, pinned in requirements.txt. The listing no longer mentions Android or the dashboard.
