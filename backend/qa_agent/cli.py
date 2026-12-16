"""`qa` command-line interface. Runs share the dashboard's database, so CLI runs show up in the dashboard."""

from __future__ import annotations

import asyncio
import glob
import sys
from pathlib import Path
from typing import Any

import typer
from rich.console import Console
from rich.table import Table

from qa_agent.config import REPO_ROOT, AppConfig, get_settings, load_app_config

app = typer.Typer(
    help="QA Agent — AI exploratory tester for web and Android apps.",
    no_args_is_help=True,
    add_completion=False,
)
apps_cmd = typer.Typer(help="Manage app configs.", no_args_is_help=True)
findings_cmd = typer.Typer(help="Browse findings.", no_args_is_help=True)
cases_cmd = typer.Typer(help="Manage scripted test cases.", no_args_is_help=True)
app.add_typer(apps_cmd, name="apps")
app.add_typer(findings_cmd, name="findings")
app.add_typer(cases_cmd, name="cases")
for _stream in (sys.stdout, sys.stderr):
    # Windows consoles default to cp1252; we print ✓/✗/emoji test data.
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[union-attr]
    except (AttributeError, ValueError):
        pass
console = Console()
err = Console(stderr=True)

SEV_STYLE = {"critical": "bold red", "major": "dark_orange", "minor": "yellow", "trivial": "grey50"}
EXIT_OK, EXIT_FAIL, EXIT_RUN_ERROR, EXIT_USAGE = 0, 1, 2, 3


def _db() -> str:
    from qa_agent.db.session import db_session, ensure_local_user, init_db

    init_db()
    with db_session() as s:
        return ensure_local_user(s)


def _resolve_path(p: str) -> Path:
    path = Path(p)
    if not path.exists() and (REPO_ROOT / p).exists():
        path = REPO_ROOT / p
    return path


# ------------------------------------------------------------------ apps


@apps_cmd.command("list")
def apps_list() -> None:
    """List configured apps."""
    from sqlalchemy import select

    from qa_agent.db.models import App
    from qa_agent.db.session import db_session

    owner = _db()
    with db_session() as s:
        rows = s.scalars(select(App).where(App.owner_id == owner).order_by(App.name)).all()
        if not rows:
            console.print(
                "No apps yet. Add one with [bold]qa apps add --file configs/example-web.yaml[/bold]."
            )
            return
        t = Table("Name", "Platforms", "Target", "ID")
        for a in rows:
            cfg = a.config
            target = (
                (cfg.get("web") or {}).get("base_url") or (cfg.get("android") or {}).get("package") or "-"
            )
            t.add_row(a.name, ", ".join(a.platforms), target, a.id)
        console.print(t)


@apps_cmd.command("add")
def apps_add(
    file: Path | None = typer.Option(None, "--file", "-f", help="App config YAML (see configs/)."),
    name: str | None = typer.Option(None, help="App name (when not using --file)."),
    url: str | None = typer.Option(None, help="Web base URL (when not using --file)."),
    start_path: str = typer.Option("/", help="Web start path."),
    package: str | None = typer.Option(None, help="Android package name."),
    apk: str | None = typer.Option(None, help="Android APK path."),
    activity: str | None = typer.Option(None, help="Android launch activity."),
) -> None:
    """Add or update an app (from a YAML file or flags)."""
    from qa_agent.db import repo
    from qa_agent.db.session import db_session

    owner = _db()
    if file:
        cfg = load_app_config(_resolve_path(str(file)))
    else:
        if not name or not (url or package):
            err.print("Give --file, or --name with --url (web) and/or --package (android).")
            raise typer.Exit(EXIT_USAGE)
        data: dict[str, Any] = {"name": name, "platforms": []}
        if url:
            data["platforms"].append("web")
            data["web"] = {"base_url": url, "start_path": start_path}
        if package:
            data["platforms"].append("android")
            data["android"] = {"package": package, "apk_path": apk, "activity": activity}
        cfg = AppConfig.model_validate(data)
    with db_session() as s:
        row = repo.upsert_app(s, owner, cfg)
        console.print(f"Saved app [bold]{row.name}[/bold] ({row.id}) for {', '.join(row.platforms)}.")


@apps_cmd.command("show")
def apps_show(name: str) -> None:
    """Show an app's configuration."""
    import yaml

    from qa_agent.db import repo
    from qa_agent.db.session import db_session

    owner = _db()
    with db_session() as s:
        row = repo.find_app(s, owner, name)
        if row is None:
            err.print(f"App '{name}' not found.")
            raise typer.Exit(EXIT_USAGE)
        console.print(yaml.safe_dump(row.config, sort_keys=False, allow_unicode=True))


# ------------------------------------------------------------------ run


def _cli_sink_printer(event: dict[str, Any]) -> None:
    t = event.get("type")
    if t == "step":
        st = event["step"]
        mark = "[green]✓[/green]" if st.get("ok") else "[red]✗[/red]"
        b = event.get("budget") or {}
        console.print(
            f"{mark} [dim]{st['index']:>3}[/dim] {st.get('description', '')}  [dim]{st.get('screen_name', '')} · ${b.get('cost_usd', 0):.2f}[/dim]"
        )
        if st.get("error"):
            console.print(f"      [dim red]{st['error']}[/dim red]")
    elif t == "finding":
        f = event["finding"]
        console.print(
            f"   [{SEV_STYLE.get(f['severity'], '')}]● {f['severity'].upper()}[/] {f['title']} [dim]({f['source']})[/dim]"
        )
    elif t == "case_result":
        r = event["result"]
        color = {"passed": "green", "failed": "red", "blocked": "yellow"}.get(r["status"], "magenta")
        console.print(f"[bold {color}]{r['case_id']} {r['status'].upper()}[/] {r['title']}")
    elif t == "log" and event.get("level") in ("warning", "error"):
        console.print(f"   [yellow]! {event['message']}[/yellow]")


@app.command()
def run(
    app_ref: str = typer.Option(..., "--app", help="App name/id, or path to an app config YAML."),
    platform: str = typer.Option("web", help="web | android (ios: coming soon)"),
    mode: str = typer.Option("explore", help="explore | scripted | hybrid"),
    charter: str = typer.Option("", help="Exploration charter."),
    cases: list[str] = typer.Option([], "--cases", help="Test case YAML files/globs (repeatable)."),
    tags: list[str] = typer.Option([], "--tags", help="Select test cases by tag (repeatable)."),
    suite: str | None = typer.Option(None, help="Run a named suite."),
    max_steps: int | None = typer.Option(None, "--max-steps"),
    max_minutes: float | None = typer.Option(None, "--max-minutes"),
    max_cost: float | None = typer.Option(None, "--max-cost"),
    headless: bool = typer.Option(
        False, "--headless", help="CI mode: never ask for approvals (destructive actions are skipped)."
    ),
    persona: str | None = typer.Option(None, help="first-time | power-user | screen-reader | slow-network"),
    llm: str | None = typer.Option(
        None, help="anthropic | heuristic (default: anthropic if ANTHROPIC_API_KEY is set)."
    ),
    hybrid_steps: int = typer.Option(
        10, help="Exploration steps after each case in hybrid mode (if the case has no explore_after)."
    ),
    fail_on: str | None = typer.Option(
        None,
        "--fail-on",
        help="Exit 1 if a finding is at least this severity (critical|major|minor|trivial|none).",
    ),
    report: list[str] = typer.Option(
        [], "--report", help="Write a report after the run, e.g. bug:html (repeatable)."
    ),
) -> None:
    """Run the agent. Exit codes: 0 ok, 1 failed cases / findings over threshold, 2 run error, 3 usage error."""
    from sqlalchemy import select

    from qa_agent.agent.loop import RunControl
    from qa_agent.db import repo
    from qa_agent.db.models import App, Run, SuiteRow
    from qa_agent.db.session import db_session
    from qa_agent.runner.execution import execute_run, run_exit_code

    settings = get_settings()
    if mode not in ("explore", "scripted", "hybrid"):
        err.print(f"Unknown mode {mode!r}.")
        raise typer.Exit(EXIT_USAGE)
    if platform == "ios":
        err.print("iOS support is planned but not implemented yet (see README → iOS roadmap).")
        raise typer.Exit(EXIT_USAGE)
    if platform not in ("web", "android"):
        err.print(f"Unknown platform {platform!r}.")
        raise typer.Exit(EXIT_USAGE)
    owner = _db()
    with db_session() as s:
        repo.sync_cases_from_folder(s, owner, settings.test_cases_dir)
        app_path = _resolve_path(app_ref)
        app_row: App | None
        if app_ref.endswith((".yaml", ".yml")) and app_path.exists():
            app_row = repo.upsert_app(s, owner, load_app_config(app_path))
        else:
            app_row = repo.find_app(s, owner, app_ref)
        if app_row is None:
            err.print(f"App '{app_ref}' not found. Use `qa apps list` or pass a config file.")
            raise typer.Exit(EXIT_USAGE)
        ids: list[str] = []
        for pattern in cases:
            matches = glob.glob(pattern) or glob.glob(str(REPO_ROOT / pattern))
            if not matches:
                err.print(f"No test case files match {pattern!r}.")
                raise typer.Exit(EXIT_USAGE)
            for m in sorted(matches):
                try:
                    row = repo.upsert_case(
                        s,
                        owner,
                        Path(m).read_text(encoding="utf-8"),
                        source="file",
                        path=str(Path(m).resolve()),
                    )
                except ValueError as e:
                    err.print(f"Invalid test case {m}: {e}")
                    raise typer.Exit(EXIT_USAGE) from e
                ids.append(row.case_id)
        ids += [f"tag:{t.lower()}" for t in tags]
        if suite:
            srow = s.scalar(select(SuiteRow).where(SuiteRow.owner_id == owner, SuiteRow.name == suite))
            if srow is None:
                err.print(f"Suite '{suite}' not found.")
                raise typer.Exit(EXIT_USAGE)
            ids += list(srow.case_ids) + [f"tag:{t}" for t in srow.tags]
        if mode in ("scripted", "hybrid") and not ids:
            err.print("Scripted/hybrid runs need --cases, --tags or --suite.")
            raise typer.Exit(EXIT_USAGE)
        budgets = {
            k: v
            for k, v in {"max_steps": max_steps, "max_minutes": max_minutes, "max_cost_usd": max_cost}.items()
            if v is not None
        }
        run_row = Run(
            owner_id=owner,
            app_id=app_row.id,
            platform=platform,
            mode=mode,
            charter=charter,
            persona=persona,
            budgets=budgets,
            test_case_ids=ids,
            hybrid_explore_steps=hybrid_steps,
            llm=llm or settings.effective_llm,
            headless_ci=headless,
            source="cli",
        )
        s.add(run_row)
        s.flush()
        run_id, app_name, llm_kind = run_row.id, app_row.name, run_row.llm
    console.print(
        f"[bold]QA Agent[/bold] run [cyan]{run_id}[/cyan] · {app_name} · {platform} · {mode} · LLM: {llm_kind}"
    )
    if llm_kind != "anthropic":
        console.print(
            "[yellow]Offline heuristic mode (no ANTHROPIC_API_KEY): deterministic oracles only, no semantic judgments.[/yellow]"
        )
    console.print("[dim]Use against staging/test environments with test accounts only.[/dim]")

    control = RunControl()

    async def broadcast(_rid: str, event: dict[str, Any]) -> None:
        _cli_sink_printer(event)
        if event.get("type") == "approval_request" and not headless:
            req = event["request"]
            loop = asyncio.get_running_loop()

            def ask() -> bool:
                return typer.confirm(
                    f"\nApprove destructive action: {req['description']} (matched '{req['keyword']}')?",
                    default=False,
                )

            approved = await loop.run_in_executor(None, ask)
            control.resolve_approval(req["id"], approved)

    try:
        status = asyncio.run(execute_run(run_id, control, broadcast))
    except KeyboardInterrupt:
        control.cancel()
        status = "cancelled"
    with db_session() as s:
        r = s.get(Run, run_id)
        assert r is not None
        stats, error, summary = r.stats or {}, r.error, r.summary
        cases_res = r.case_results or []
    console.rule()
    console.print(f"Status: [bold]{status}[/bold]" + (f" — [red]{error}[/red]" if error else ""))
    if summary:
        console.print(summary)
    fc = stats.get("findings", {})
    console.print(
        f"Steps {stats.get('steps', 0)} · {stats.get('minutes', 0):.1f} min · ${stats.get('cost_usd', 0):.2f} · "
        f"findings: " + ", ".join(f"{k} {v}" for k, v in fc.items() if v)
        if fc
        else "findings: none"
    )
    if cases_res:
        console.print("Cases: " + ", ".join(f"{c['case_id']}={c['status']}" for c in cases_res))
    for spec in report:
        rtype, _, fmt = spec.partition(":")
        path = _write_report(run_id, rtype, fmt or "html", None)
        console.print(f"Report: {path}")
    console.print(f"Dashboard: http://127.0.0.1:8000/runs/{run_id}")
    code = run_exit_code(run_id, fail_on or settings.fail_on_severity)
    raise typer.Exit(code)


# ------------------------------------------------------------------ report


def _write_report(run_id: str, rtype: str, fmt: str, out: Path | None) -> Path:
    from qa_agent.reporting.generate import generate_report

    row = asyncio.run(generate_report(run_id, rtype, fmt, out_path=out))
    return Path(row.path)


@app.command("report")
def report_cmd(
    run_id: str,
    type_: str = typer.Option("bug", "--type", help="bug | execution | a11y | release"),
    fmt: str = typer.Option("html", "--format", help="html | md | pdf"),
    out: Path | None = typer.Option(None, "--out", "-o", help="Output file path."),
) -> None:
    """Generate a report for a run."""
    _db()
    try:
        path = _write_report(run_id, type_, fmt, out)
    except ValueError as e:
        err.print(str(e))
        raise typer.Exit(EXIT_USAGE) from e
    console.print(f"Wrote {path}")


# ------------------------------------------------------------------ findings


@findings_cmd.command("list")
def findings_list(
    app_ref: str | None = typer.Option(None, "--app"),
    severity: str | None = typer.Option(None, "--severity", help="e.g. major+  or  minor,trivial"),
    status: str | None = typer.Option(None, "--status", help="new,confirmed,dismissed,fixed"),
    run_id: str | None = typer.Option(None, "--run"),
    limit: int = typer.Option(100, "--limit"),
) -> None:
    """List findings across runs."""
    from sqlalchemy import select

    from qa_agent.db import repo
    from qa_agent.db.models import App, FindingRow
    from qa_agent.db.session import db_session
    from qa_agent.reporting.findings import parse_severity_filter

    owner = _db()
    with db_session() as s:
        stmt = select(FindingRow).join(App, App.id == FindingRow.app_id).where(App.owner_id == owner)
        if app_ref:
            a = repo.find_app(s, owner, app_ref)
            if a is None:
                err.print(f"App '{app_ref}' not found.")
                raise typer.Exit(EXIT_USAGE)
            stmt = stmt.where(FindingRow.app_id == a.id)
        if severity:
            stmt = stmt.where(FindingRow.severity.in_(parse_severity_filter(severity)))
        if status:
            stmt = stmt.where(FindingRow.status.in_(status.split(",")))
        if run_id:
            stmt = stmt.where(FindingRow.run_id == run_id)
        rows = s.scalars(stmt.order_by(FindingRow.created_at.desc()).limit(limit)).all()
        if not rows:
            console.print("No findings.")
            return
        t = Table("Severity", "Title", "Category", "Source", "Status", "Run", "ID")
        for r in rows:
            t.add_row(
                f"[{SEV_STYLE.get(r.severity, '')}]{r.severity}[/]",
                r.title[:80],
                r.category,
                r.source,
                r.status,
                r.run_id,
                r.id,
            )
        console.print(t)


# ------------------------------------------------------------------ cases


@cases_cmd.command("validate")
def cases_validate(files: list[Path]) -> None:
    """Validate test case YAML files."""
    from qa_agent.agent.scripted import TestCaseError, parse_test_case

    bad = 0
    for f in files:
        try:
            tc = parse_test_case(f.read_text(encoding="utf-8"))
            console.print(
                f"[green]✓[/green] {f}: {tc.id} — {len(tc.steps)} steps, {len(tc.expect)} expectations"
            )
        except TestCaseError as e:
            bad += 1
            console.print(f"[red]✗[/red] {f}: {e}")
    raise typer.Exit(EXIT_FAIL if bad else EXIT_OK)


@cases_cmd.command("sync")
def cases_sync() -> None:
    """Load test cases and suites from the test_cases/ folder into the database."""
    from qa_agent.db import repo
    from qa_agent.db.session import db_session

    owner = _db()
    with db_session() as s:
        res = repo.sync_cases_from_folder(s, owner, get_settings().test_cases_dir)
    console.print(f"Loaded {res['loaded']} cases and {res['suites']} suites.")
    for e in res["errors"]:
        console.print(f"[red]✗[/red] {e['path']}: {e['error']}")


# ------------------------------------------------------------------ serve / doctor


def _port_free(host: str, port: int) -> bool:
    import socket

    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        try:
            s.bind((host, port))
        except OSError:
            return False
    return True


def _pick_port(host: str, preferred: int) -> int:
    if _port_free(host, preferred):
        return preferred
    for p in range(preferred + 1, preferred + 50):
        if _port_free(host, p):
            return p
    return preferred


def _wait_until_ready(url: str, timeout_s: float = 60.0) -> bool:
    import time
    import urllib.request

    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        try:
            urllib.request.urlopen(f"{url}api/health", timeout=1)
            return True
        except Exception:
            time.sleep(0.15)
    return False


def _open_browser_when_ready(url: str) -> None:
    """Wait for the server health endpoint, then open the dashboard in the default browser."""
    import threading
    import webbrowser

    def worker() -> None:
        if _wait_until_ready(url):
            webbrowser.open(url)

    threading.Thread(target=worker, name="qa-open-browser", daemon=True).start()


def _start_server_in_thread(app: object, host: str, port: int) -> tuple[object, object]:
    """Run uvicorn off the main thread so the GUI toolkit can own it (pywebview requires this)."""
    import threading

    import uvicorn

    class _Server(uvicorn.Server):
        def install_signal_handlers(self) -> None:  # only legal on the main thread
            pass

    server = _Server(uvicorn.Config(app, host=host, port=port, log_level="warning"))  # type: ignore[arg-type]
    thread = threading.Thread(target=server.run, name="qa-server", daemon=True)
    thread.start()
    return server, thread


@app.command()
def desktop(
    port: int = typer.Option(8000, help="Preferred port (a free port is picked if busy)."),
    window: bool = typer.Option(
        True,
        "--window/--browser",
        help="Open a native app window (needs `uv sync --extra desktop`) or just your browser.",
    ),
    no_browser: bool = typer.Option(False, "--no-browser", help="Start the server only, no window."),
) -> None:
    """Run QA Agent as a desktop app on this machine.

    Serves the dashboard, then opens it in a native window (WebView2 on Windows) or your default
    browser. Everything runs locally: Playwright, the database in data/ and artifacts in runs/.
    Closing the window (or Ctrl+C) stops it.
    """
    import uvicorn

    from qa_agent.api.app import create_app

    settings = get_settings()
    dist = settings.frontend_dist
    if not (dist / "index.html").exists():
        err.print(
            "[yellow]Dashboard build not found.[/yellow] Build it once with:\n"
            "  cd frontend && npm install && npm run build\n"
            "Then run `qa desktop` again."
        )
        raise typer.Exit(EXIT_USAGE)
    host = "127.0.0.1"
    chosen = _pick_port(host, port)
    url = f"http://{host}:{chosen}/"
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsProactorEventLoopPolicy())  # type: ignore[attr-defined]
    console.print(f"[bold]QA Agent[/bold] on [cyan]{url}[/cyan]")
    console.print(f"[dim]Data: {settings.data_dir}  Artifacts: {settings.runs_dir}[/dim]")
    if settings.api_token.strip():
        console.print(
            f"[dim]QA_AGENT_API_TOKEN is set: this machine ({host}) needs no token; tunnels and other "
            "devices still do.[/dim]"
        )
    if not settings.anthropic_key_present:
        console.print(
            "[dim]No AI model key yet - add it in the dashboard under Settings -> AI model key "
            "(offline heuristic mode works without one).[/dim]"
        )
    console.print("[dim]Use against staging/test environments with test accounts only. Ctrl+C to stop.[/dim]")

    if no_browser:
        uvicorn.run(create_app(serve_frontend=True), host=host, port=chosen, log_level="warning")
        return

    if window:
        try:
            import webview
        except ImportError:
            console.print(
                "[yellow]Native window unavailable[/yellow] (pywebview not installed) - opening the browser.\n"
                "  Enable it once with: uv sync --extra desktop"
            )
        else:
            server, thread = _start_server_in_thread(create_app(serve_frontend=True), host, chosen)
            if not _wait_until_ready(url):
                server.should_exit = True  # type: ignore[attr-defined]
                err.print("[red]Server did not start.[/red] See the log above.")
                raise typer.Exit(EXIT_RUN_ERROR)
            webview.create_window("QA Agent", url, width=1440, height=900, min_size=(980, 620))
            try:
                webview.start()  # blocks until the window is closed
            finally:
                server.should_exit = True  # type: ignore[attr-defined]
                thread.join(timeout=10)  # type: ignore[attr-defined]
            return

    _open_browser_when_ready(url)
    uvicorn.run(create_app(serve_frontend=True), host=host, port=chosen, log_level="warning")


@app.command()
def serve(
    host: str = typer.Option("127.0.0.1"),
    port: int = typer.Option(8000),
    no_frontend: bool = typer.Option(
        False, "--no-frontend", help="API only (use the Vite dev server for the UI)."
    ),
) -> None:
    """Start the API (+ the built dashboard, if frontend/dist exists)."""
    import uvicorn

    from qa_agent.api.app import create_app

    if sys.platform == "win32":
        # Playwright needs subprocess support -> Proactor loop on Windows
        asyncio.set_event_loop_policy(asyncio.WindowsProactorEventLoopPolicy())  # type: ignore[attr-defined]
    settings = get_settings()
    dist = settings.frontend_dist
    console.print(
        f"[bold]QA Agent[/bold] API on http://{host}:{port}"
        + (
            ""
            if no_frontend or not (dist / "index.html").exists()
            else f" · dashboard on http://{host}:{port}/"
        )
    )
    if settings.api_token.strip():
        console.print(
            "[yellow]API token required[/yellow]: QA_AGENT_API_TOKEN is set. Clients on this machine "
            "(127.0.0.1/localhost) skip it; remote/tunnel clients must send it (the dashboard shows a Connect dialog)."
        )
    uvicorn.run(create_app(serve_frontend=not no_frontend), host=host, port=port, log_level="info")


@app.command()
def doctor() -> None:
    """Check the environment: Python, DB, API key, Playwright browsers, Appium, adb/emulator."""
    from qa_agent.doctor import run_checks

    _db()
    failed = False
    for c in run_checks():
        icon = (
            "[green]✓[/green]" if c["ok"] else ("[yellow]![/yellow]" if c["ok"] is None else "[red]✗[/red]")
        )
        console.print(f"{icon} [bold]{c['name']}[/bold]: {c['detail']}")
        if not c["ok"] and c["fix"]:
            console.print(f"    [dim]→ {c['fix']}[/dim]")
        if c["ok"] is False and c["required"]:
            failed = True
    console.print(
        "\n[bold red]Required checks failed.[/bold red]"
        if failed
        else "\n[bold green]Ready.[/bold green] (warnings are optional features)"
    )
    raise typer.Exit(EXIT_FAIL if failed else EXIT_OK)


def main() -> None:  # pragma: no cover
    app()


if __name__ == "__main__":  # pragma: no cover
    main()
