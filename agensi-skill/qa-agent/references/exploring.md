# What to try

Pick what fits the page and the charter. Think about what a hurried, confused or careless user would do, and look at the screen after each step.

## First pass: does the main path work?

Do the most important task from start to finish with normal input. Check that every number, name and message is right. If this breaks, report it before anything else.

## Forms

- Submit it empty, then with one required field missing at a time. Does the message name the right field?
- Wrong formats: `a@b`, letters in a number field, a past date, spaces only.
- Edges: `0`, `-1`, `999999999`, one character, 300 characters.
- Text that often breaks things: `O'Brien`, `Ana 🚀 Łódź`, `<b>bold</b>`.
- Click submit three times quickly (`"times": 3`). Is it sent more than once?
- After an error, is the typed text still there?

## Lists, search and carts

- Search for nothing, for something that does not exist, and for one letter.
- Set a quantity to `0` and `-1`. Do the arithmetic yourself: line total, subtotal, discount, tax, total.
- Empty state: does an empty list or cart explain what to do?

## Navigation

- Follow every link in the header and footer once.
- Use `back` and `reload` halfway through a task. Is work lost or repeated?
- Open an address that does not exist, and a detail page with an id that does not exist.
- Look for dead ends: a page with no way onward.
- Open a signed-in page without signing in.

## Look and feel (from the screenshots)

- Cut-off, overlapping or hard-to-read text; pale text on a pale background.
- Spinners that never stop; buttons that give no sign that they worked.
- Repeat the main path with `--mobile`.

## When to stop

Stop when the budget is used, when the charter is covered, or when two rounds in a row show nothing new. Then list what you did not cover.
