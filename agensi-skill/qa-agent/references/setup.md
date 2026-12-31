# Setup

Ask the user before running these commands. They create one folder, then download Playwright from PyPI and Chromium from Playwright's download server. The browser needs about 1 GB of disk space.

Needs Python 3.10 or newer (`python --version`; on macOS and Linux it may be `python3`).

Run from the user's project folder. `<skill>` is the folder that holds `SKILL.md`.

macOS or Linux:

```bash
python3 -m venv .qa-venv
.qa-venv/bin/python -m pip install -r "<skill>/requirements.txt"
.qa-venv/bin/python -m playwright install chromium
```

Windows (PowerShell):

```powershell
python -m venv .qa-venv
.qa-venv\Scripts\python -m pip install -r "<skill>\requirements.txt"
.qa-venv\Scripts\python -m playwright install chromium
```

From then on, run the script with `.qa-venv/bin/python` (Windows: `.qa-venv\Scripts\python`).

If Linux reports missing system libraries, `playwright install-deps chromium` installs them. It needs administrator rights, so let the user run it.

Check it: run `explore.py` with only `--url` set to the user's app. It should print `Page now:`.

## Keep results out of version control

Suggest adding `.qa-venv/` and `qa-runs/` to `.gitignore`. Screenshots can contain private data.

## Test logins

The user sets the values in the terminal that starts the agent, using names that begin with `QA_`:

- macOS or Linux: `export QA_USER=...` and `export QA_PASSWORD=...`
- Windows PowerShell: `$env:QA_USER = "..."` and `$env:QA_PASSWORD = "..."`

They should use a test account, never a real customer's. The script types the values, and replaces them with `{{env:NAME}}` in everything it prints or writes. In screenshots it covers password fields and any field it typed a secret into. It cannot hide a value that the app itself shows elsewhere on the page, such as an email address in a header.

## Remove it

Delete `.qa-venv` and `qa-runs`. `python -m playwright uninstall` (run before deleting) removes the browser.
