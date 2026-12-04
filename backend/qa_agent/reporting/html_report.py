"""Self-contained HTML reports (screenshots inlined as base64), printable to PDF."""

from __future__ import annotations

import base64
import time
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape
from markupsafe import Markup, escape

from qa_agent import __version__
from qa_agent.reporting.analysis import REPORT_TITLES, ReportData
from qa_agent.reporting.findings import Finding

_ENV = Environment(
    loader=FileSystemLoader(Path(__file__).parent / "templates"),
    autoescape=select_autoescape(["html", "j2"]),
    trim_blocks=True,
    lstrip_blocks=True,
)
MAX_IMAGE_BYTES = 1_500_000


def _img_tag(run_dir: Path, rel: str | None) -> Markup:
    if not rel:
        return Markup("")
    p = (run_dir / rel).resolve()
    try:
        if not p.is_relative_to(run_dir.resolve()) or not p.is_file() or p.stat().st_size > MAX_IMAGE_BYTES:
            return Markup("")
        data = base64.standard_b64encode(p.read_bytes()).decode()
    except OSError:
        return Markup("")
    return Markup(f'<img class="shot" alt="Screenshot evidence" src="data:image/png;base64,{data}">')


def render_html(d: ReportData, rtype: str) -> str:
    def img(rel: str | None) -> Markup:
        return _img_tag(d.run_dir, rel)

    def finding_card(f: Finding, full: bool) -> Markup:
        parts = [f'<div class="finding {f.severity}"><div class="head">']
        parts.append(
            f'<span class="badge sev-{f.severity}">{f.severity}</span><h3>{escape(f.title)}</h3></div>'
        )
        tags = [f.category, f.source, f"confidence {f.confidence:.0%}"]
        if f.occurrences > 1:
            tags.append(f"seen {f.occurrences}×")
        if f.wcag:
            tags.append("WCAG " + ", ".join(f.wcag))
        if f.screen_name:
            tags.append(f"screen: {f.screen_name}")
        parts.append("<div>" + "".join(f'<span class="tag">{escape(t)}</span>' for t in tags) + "</div>")
        if f.description:
            parts.append(f"<p>{escape(f.description)}</p>")
        if f.expected or f.actual:
            parts.append(
                f'<div class="ea"><div><b>Expected</b>{escape(f.expected or "-")}</div>'
                f"<div><b>Actual</b>{escape(f.actual or '-')}</div></div>"
            )
        if full and f.repro_steps:
            items = "".join(f"<li>{escape(s.split('. ', 1)[-1])}</li>" for s in f.repro_steps)
            parts.append(f'<div class="small muted">Steps to reproduce</div><ol class="repro">{items}</ol>')
        if f.evidence.request:
            parts.append(f'<div class="small">Request: <code>{escape(f.evidence.request)}</code></div>')
        if f.evidence.log_excerpt:
            parts.append(f"<pre>{escape(f.evidence.log_excerpt[:1500])}</pre>")
        if full or f.severity in ("critical", "major"):
            parts.append(str(img(f.evidence.screenshot)))
        parts.append("</div>")
        return Markup("".join(parts))

    tpl = _ENV.get_template("report.html.j2")
    return tpl.render(
        d=d,
        rtype=rtype,
        title=REPORT_TITLES[rtype],
        img=img,
        finding_card=finding_card,
        version=__version__,
        fmt_time=lambda ts: time.strftime("%Y-%m-%d %H:%M", time.localtime(ts)) if ts else "-",
    )
