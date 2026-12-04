"""Findings: model, dedupe, known-issue suppression and reproduction steps."""

from __future__ import annotations

import difflib
import re
import time
import uuid
from typing import Any, Literal

from pydantic import BaseModel, Field

from qa_agent.config import SEVERITY_ORDER, Severity

Category = Literal[
    "crash",
    "functional",
    "visual",
    "accessibility",
    "performance",
    "network",
    "ux",
    "content",
    "security-hint",
]
CATEGORIES: tuple[str, ...] = (
    "crash",
    "functional",
    "visual",
    "accessibility",
    "performance",
    "network",
    "ux",
    "content",
    "security-hint",
)
Source = Literal["deterministic", "llm-judgment"]
TriageStatus = Literal["new", "confirmed", "dismissed", "fixed"]


class Evidence(BaseModel):
    screenshot: str | None = None  # path relative to the run dir
    log_excerpt: str | None = None
    request: str | None = None  # "GET /api/x -> 500"
    element: dict[str, Any] | None = None
    url: str | None = None
    extra: dict[str, Any] = Field(default_factory=dict)


class Finding(BaseModel):
    id: str = Field(default_factory=lambda: uuid.uuid4().hex[:10])
    title: str
    description: str = ""
    severity: Severity = "minor"
    category: Category = "functional"
    confidence: float = Field(0.8, ge=0, le=1)
    source: Source = "deterministic"
    oracle: str = ""
    expected: str = ""
    actual: str = ""
    screen_fingerprint: str = ""
    screen_name: str = ""
    url: str | None = None
    step_index: int | None = None
    evidence: Evidence = Field(default_factory=Evidence)
    repro_steps: list[str] = Field(default_factory=list)
    environment: dict[str, Any] = Field(default_factory=dict)
    dedupe_key: str | None = None
    occurrences: int = 1
    status: TriageStatus = "new"
    wcag: list[str] = Field(default_factory=list)
    created_at: float = Field(default_factory=time.time)

    @property
    def needs_review(self) -> bool:
        return self.source == "llm-judgment" and self.confidence < 0.6

    def key(self) -> str:
        return self.dedupe_key or f"{self.category}|{self.screen_fingerprint}|{normalize_title(self.title)}"


_NOISE = re.compile(r"[\d#]+|e\d+\b")


def normalize_title(t: str) -> str:
    return " ".join(_NOISE.sub("", t.lower()).split())


def similar(a: str, b: str, threshold: float = 0.82) -> bool:
    na, nb = normalize_title(a), normalize_title(b)
    if not na or not nb:
        return False
    if na == nb:
        return True
    short, long_ = sorted((na, nb), key=len)
    if len(short) >= 12 and short in long_:
        return True
    return difflib.SequenceMatcher(None, na, nb).ratio() >= threshold


def severity_at_least(sev: str, threshold: str) -> bool:
    return SEVERITY_ORDER.get(sev, 0) >= SEVERITY_ORDER.get(threshold, 0)


def parse_severity_filter(expr: str) -> set[str]:
    """``major+`` → {critical, major}; ``minor`` → {minor}; ``major,critical`` → both."""
    out: set[str] = set()
    for part in expr.split(","):
        part = part.strip().lower()
        if not part:
            continue
        if part.endswith("+"):
            base = part[:-1]
            out |= {s for s in SEVERITY_ORDER if severity_at_least(s, base)}
        else:
            out.add(part)
    return out


class FindingStore:
    """In-run finding collection with dedupe and known-issue suppression."""

    def __init__(self, known_issues: list[dict[str, Any]] | None = None) -> None:
        self.findings: list[Finding] = []
        # dismissed findings from previous runs of this app: {"title", "category", "dedupe_key"}
        self.known = known_issues or []
        self.suppressed: list[Finding] = []

    def is_known(self, f: Finding) -> bool:
        for k in self.known:
            if f.dedupe_key and k.get("dedupe_key") and f.dedupe_key == k["dedupe_key"]:
                return True
            if k.get("category") in (None, f.category) and similar(k.get("title", ""), f.title):
                return True
        return False

    def find_duplicate(self, f: Finding) -> Finding | None:
        for existing in self.findings:
            if f.dedupe_key and existing.dedupe_key == f.dedupe_key:
                return existing
            if (
                existing.category == f.category
                and existing.screen_fingerprint == f.screen_fingerprint
                and similar(existing.title, f.title)
            ):
                return existing
        return None

    def add(self, f: Finding) -> tuple[Finding, bool]:
        """Returns (finding, is_new). Duplicates bump ``occurrences`` on the existing finding."""
        if self.is_known(f):
            self.suppressed.append(f)
            return f, False
        dup = self.find_duplicate(f)
        if dup:
            dup.occurrences += 1
            if SEVERITY_ORDER[f.severity] > SEVERITY_ORDER[dup.severity]:
                dup.severity = f.severity
            dup.confidence = max(dup.confidence, f.confidence)
            return dup, False
        self.findings.append(f)
        return f, True

    def counts(self) -> dict[str, int]:
        out = {s: 0 for s in SEVERITY_ORDER}
        for f in self.findings:
            out[f.severity] += 1
        return out


def dedupe(findings: list[Finding]) -> list[Finding]:
    store = FindingStore()
    for f in findings:
        store.add(f.model_copy())
    return store.findings


# ------------------------------------------------------------------ repro steps


class StepLike(BaseModel):
    index: int
    description: str
    action_type: str
    ok: bool = True
    url: str | None = None
    is_reset: bool = False


def build_repro_steps(
    steps: list[StepLike],
    finding_step: int,
    start_url: str | None,
    finding_title: str,
) -> list[str]:
    """Minimal human-readable repro: steps from the last reset up to the finding.

    Drops waits/failed actions/finish markers and collapses immediate repeats. If a direct navigation happened,
    earlier navigation-only steps are dropped (the URL is enough) but form input (e.g. login) is kept.
    """
    relevant = [s for s in steps if s.index <= finding_step]
    last_reset = max((i for i, s in enumerate(relevant) if s.is_reset), default=-1)
    relevant = relevant[last_reset + 1 :]
    out: list[str] = []
    if start_url:
        out.append(f"Open {start_url}")
    for s in relevant:
        if not s.ok or s.action_type in ("wait", "done"):
            continue
        if out and out[-1] == s.description:
            continue
        out.append(s.description)
    # If there's a direct navigation, earlier pure-navigation taps can go.
    nav_idx = max((i for i, d in enumerate(out) if d.startswith("Open URL")), default=-1)
    if nav_idx > 0:
        head = out[:nav_idx]
        kept = []
        for i, d in enumerate(head):
            is_form_submit = d.startswith("Tap") and i > 0 and head[i - 1].startswith("Type")
            if (d.startswith(("Type", "Open ")) and not d.startswith("Open URL")) or is_form_submit:
                kept.append(d)
        out = kept + out[nav_idx:]
    out.append(f"Observe: {finding_title}")
    return [f"{i}. {d}" for i, d in enumerate(out, 1)]
