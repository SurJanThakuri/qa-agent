"""Generate and persist a report (HTML / Markdown / PDF) for a run."""

from __future__ import annotations

import time
from pathlib import Path

from qa_agent.db.models import ReportRow
from qa_agent.db.session import db_session
from qa_agent.reporting.analysis import load_report_data
from qa_agent.reporting.html_report import render_html
from qa_agent.reporting.markdown_report import render_markdown

REPORT_TYPES = ("bug", "execution", "a11y", "release")
FORMATS = ("html", "md", "pdf")


async def html_to_pdf(html: str, out: Path) -> None:
    """Print HTML to PDF with headless Chromium (already a dependency for the web driver)."""
    from playwright.async_api import async_playwright

    async with async_playwright() as p:
        browser = await p.chromium.launch()
        try:
            page = await browser.new_page()
            await page.emulate_media(media="print", color_scheme="light")
            await page.set_content(html, wait_until="load")
            await page.pdf(
                path=str(out),
                format="A4",
                print_background=True,
                margin={"top": "14mm", "bottom": "14mm", "left": "12mm", "right": "12mm"},
            )
        finally:
            await browser.close()


async def render_report(run_id: str, rtype: str, fmt: str) -> tuple[bytes, str]:
    if rtype not in REPORT_TYPES:
        raise ValueError(f"unknown report type {rtype!r} (use {', '.join(REPORT_TYPES)})")
    if fmt not in FORMATS:
        raise ValueError(f"unknown format {fmt!r} (use {', '.join(FORMATS)})")
    d = load_report_data(run_id)
    if fmt == "md":
        return render_markdown(d, rtype).encode("utf-8"), "md"
    html = render_html(d, rtype)
    if fmt == "html":
        return html.encode("utf-8"), "html"
    tmp = d.run_dir / "reports" / f".tmp-{time.time_ns()}.pdf"
    tmp.parent.mkdir(parents=True, exist_ok=True)
    await html_to_pdf(html.replace('<html lang="en">', '<html lang="en" class="print">', 1), tmp)
    data = tmp.read_bytes()
    tmp.unlink(missing_ok=True)
    return data, "pdf"


async def generate_report(run_id: str, rtype: str, fmt: str, out_path: Path | None = None) -> ReportRow:
    data, ext = await render_report(run_id, rtype, fmt)
    d_dir = load_report_data(run_id).run_dir / "reports"
    d_dir.mkdir(parents=True, exist_ok=True)
    path = out_path or d_dir / f"{rtype}-report-{run_id}-{time.strftime('%Y%m%d-%H%M%S')}.{ext}"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    with db_session() as s:
        row = ReportRow(run_id=run_id, type=rtype, format=fmt, path=str(path))
        s.add(row)
        s.flush()
        s.expunge(row)
    return row
