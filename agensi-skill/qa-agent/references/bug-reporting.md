# Reporting bugs

Report only what comes from a run. If there is no results folder, there is nothing to report.

## Before reporting

1. Reproduce each bug once with the shortest steps file that still shows it.
2. Open the screenshot and check that it shows what you are about to write.
3. Merge duplicates. One failed request often causes an HTTP error, a broken image and an error message; that is one bug.
4. Decide the severity for the user, not by the script's label:
   - **critical:** the main task is impossible, or data or money is lost
   - **major:** a feature is broken or gives wrong results
   - **minor:** annoying, but there is a way around it
   - **trivial:** cosmetic

## Format

Start with one line: how many bugs by severity, how many steps, and what was tested. Then one entry per bug, worst first:

```markdown
### [major] Saving a profile fails when the name contains an emoji
- Where: /profile
- Expected: the profile is saved
- Actual: the page shows "Error 500: undefined"
- Steps: 1. Sign in 2. Open Profile 3. Enter "Ana 🚀" as the display name 4. Click "Save profile"
- Evidence: qa-runs/profile-2/006.png; POST /api/profile returned 500
- Found by: automatic check
```

`Found by` is `automatic check` or `my judgment`. For a judgment you are unsure of, add "needs a human check".

End with:

- steps that were skipped as risky, so the user can decide about them;
- what was not covered;
- where the steps files and results are.

No bugs is a valid result. Write "no bugs found in 40 steps", not "the app has no bugs".

## Sharing

Results can contain private data. Do not post them to an issue tracker, chat or website unless the user asks for that exact action. Check the screenshots first.
