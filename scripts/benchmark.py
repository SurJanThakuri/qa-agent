"""Benchmark: run the agent in exploratory mode against buggy-shop-web and score it against the planted bugs.

  uv run --project backend python scripts/benchmark.py                   # heuristic (offline) LLM
  ANTHROPIC_API_KEY=… uv run --project backend python scripts/benchmark.py --llm anthropic --steps 80

Writes runs/benchmark/<timestamp>/ (steps, screenshots, results.json) and prints a Markdown section that can be
pasted into BENCHMARK.md (or use --write to update BENCHMARK.md's results table automatically).
"""

from __future__ import annotations

import argparse
import asyncio
import importlib.util
import json
import os
import re
import socket
import sys
import threading
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
DEMO = ROOT / "demo-apps" / "buggy-shop-web"
sys.path.insert(0, str(ROOT / "backend"))

from qa_agent.agent.explorer import run_exploration  # noqa: E402
from qa_agent.agent.llm import create_llm  # noqa: E402
from qa_agent.agent.loop import AgentSession, SessionConfig  # noqa: E402
from qa_agent.config import AppConfig, Budgets, DestructiveRules, TestAccount, WebConfig  # noqa: E402
from qa_agent.drivers.web import WebDriver  # noqa: E402
from qa_agent.reporting.findings import Finding  # noqa: E402


def start_demo() -> str:
    import uvicorn

    spec = importlib.util.spec_from_file_location("buggy_shop", DEMO / "server.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]

    class Srv(uvicorn.Server):
        def install_signal_handlers(self) -> None:
            pass

    srv = Srv(uvicorn.Config(mod.create_app(), host="127.0.0.1", port=port, log_level="error"))
    threading.Thread(target=srv.run, daemon=True).start()
    import httpx

    for _ in range(100):
        try:
            httpx.get(f"http://127.0.0.1:{port}/api/health")
            break
        except httpx.HTTPError:
            time.sleep(0.05)
    return f"http://127.0.0.1:{port}"


def finding_text(f: Finding) -> str:
    parts = [
        f.title,
        f.description,
        f.actual,
        f.url or "",
        f.evidence.request or "",
        f.evidence.log_excerpt or "",
    ]
    parts += [json.dumps(f.evidence.element or {}), json.dumps(f.evidence.extra or {})]
    return " ".join(parts).lower()


def score(findings: list[Finding]) -> dict[str, Any]:
    bugs = json.loads((DEMO / "planted_bugs.json").read_text(encoding="utf-8"))
    matched: dict[str, list[str]] = {b["id"]: [] for b in bugs}
    unmatched: list[Finding] = []
    for f in findings:
        text = finding_text(f)
        hit = False
        for b in bugs:
            if any(re.search(p, text) for p in b["patterns"]):
                matched[b["id"]].append(f.title)
                hit = True
        if not hit:
            unmatched.append(f)
    found = [b for b in bugs if matched[b["id"]]]
    return {
        "bugs": bugs,
        "matched": matched,
        "found": [b["id"] for b in found],
        "missed": [b["id"] for b in bugs if not matched[b["id"]]],
        "unmatched": [
            {
                "title": f.title,
                "severity": f.severity,
                "category": f.category,
                "source": f.source,
                "url": f.url,
            }
            for f in unmatched
        ],
    }


async def run_once(
    url: str, llm_kind: str, steps: int, minutes: float, cost: float, out: Path, charter: str | None
) -> dict[str, Any]:
    os.environ.setdefault("QA_DEMO_USER", "test@shop.dev")
    os.environ.setdefault("QA_DEMO_PASSWORD", "password123")
    app = AppConfig(
        name="buggy-shop",
        web=WebConfig(base_url=url, start_path="/login.html"),
        test_accounts=[
            TestAccount(name="shopper", username_env="QA_DEMO_USER", password_env="QA_DEMO_PASSWORD")
        ],
        destructive=DestructiveRules(mode="skip", keywords=["delete", "deactivate"]),
        notes="Demo shop. Coupon SAVE10 gives 10% off.",
    )
    llm = create_llm(llm_kind)
    drv = WebDriver(run_dir=out, secret_names=app.secret_env_names(), record_video=False)
    session = AgentSession(
        drv,
        llm,
        app,
        SessionConfig(
            budgets=Budgets(max_steps=steps, max_minutes=minutes, max_cost_usd=cost),
            run_dir=out,
            headless_ci=True,
            visual_checks=llm.supports_vision,
        ),
    )
    t0 = time.monotonic()
    await session.start()
    try:
        reason = await run_exploration(session, charter)
        await session.final_check()
    finally:
        await session.stop()
    res = score(session.findings.findings)
    res.update(
        {
            "llm": llm_kind,
            "model": getattr(llm, "model", llm_kind),
            "stop_reason": reason,
            "steps": session.action_steps,
            "minutes": round((time.monotonic() - t0) / 60, 2),
            "cost_usd": round(session.usage.cost_usd, 4),
            "tokens_in": session.usage.input_tokens
            + session.usage.cache_read_tokens
            + session.usage.cache_write_tokens,
            "tokens_out": session.usage.output_tokens,
            "screens": len(session.app_map.screens),
            "findings_total": len(session.findings.findings),
            "findings": [
                f.model_dump(include={"title", "severity", "category", "source", "confidence", "url"})
                for f in session.findings.findings
            ],
        }
    )
    return res


def markdown(res: dict[str, Any]) -> str:
    bugs = res["bugs"]
    lines = [
        f"### {res['llm']} ({res['model']}) — {len(res['found'])}/{len(bugs)} planted bugs found",
        "",
        f"Steps {res['steps']} · {res['minutes']} min · est. cost ${res['cost_usd']:.2f} · screens {res['screens']} · "
        f"{res['findings_total']} findings ({len(res['unmatched'])} not matching a planted bug) · stop: {res['stop_reason']}",
        "",
        "| Bug | Description | Found | Matching finding(s) |",
        "|---|---|---|---|",
    ]
    for b in bugs:
        m = res["matched"][b["id"]]
        lines.append(
            f"| {b['id']} | {b['title']} | {'✅' if m else '❌'} | {'; '.join(t[:70] for t in m[:2]).replace('|', '/')} |"
        )
    lines += ["", "Findings not matching a planted bug:", ""]
    for u in res["unmatched"] or [{"title": "(none)", "severity": "", "category": "", "source": ""}]:
        lines.append(f"- [{u['severity']}/{u['category']}/{u['source']}] {u['title']}")
    return "\n".join(lines) + "\n"


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--llm", default=None, help="anthropic | heuristic (default: anthropic if a key is set)")
    ap.add_argument("--steps", type=int, default=80)
    ap.add_argument("--minutes", type=float, default=20)
    ap.add_argument("--max-cost", type=float, default=3.0)
    ap.add_argument("--charter", default=None)
    ap.add_argument("--url", default=None, help="Use an already running demo shop instead of starting one.")
    args = ap.parse_args()
    llm_kind = args.llm or ("anthropic" if os.environ.get("ANTHROPIC_API_KEY") else "heuristic")
    url = args.url or start_demo()
    out = ROOT / "runs" / "benchmark" / time.strftime("%Y%m%d-%H%M%S")
    out.mkdir(parents=True, exist_ok=True)
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsProactorEventLoopPolicy())  # type: ignore[attr-defined]
    res = asyncio.run(run_once(url, llm_kind, args.steps, args.minutes, args.max_cost, out, args.charter))
    (out / "results.json").write_text(json.dumps(res, indent=2), encoding="utf-8")
    md = markdown(res)
    (out / "results.md").write_text(md, encoding="utf-8")
    print(md)
    print(f"Artifacts: {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
