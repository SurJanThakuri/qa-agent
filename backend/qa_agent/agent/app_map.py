"""App map: screens (fingerprints), transitions and per-element coverage. Persisted per app across runs."""

from __future__ import annotations

import re
import time
from typing import Any
from urllib.parse import urljoin, urlparse

from pydantic import BaseModel, Field

from qa_agent.drivers.base import Observation
from qa_agent.drivers.ui_tree import UIElement, actionable_elements, iter_elements, screen_name


def element_key(el: UIElement) -> str:
    """Stable identity for an element across observations (ids are not stable)."""
    name = re.sub(r"\d+", "#", el.name.lower())[:50]
    extra = el.extra.get("dom_id") or el.extra.get("resource_id") or ""
    return f"{el.role}:{extra}:{name}"


class Screen(BaseModel):
    fingerprint: str
    name: str
    location: str
    first_seen: float = Field(default_factory=time.time)
    visits: int = 0
    run_visits: int = 0
    elements: dict[str, str] = Field(default_factory=dict)  # key -> label
    tried: set[str] = Field(default_factory=set)
    links: set[str] = Field(default_factory=set)  # absolute same-app URLs seen on this screen

    @property
    def untried(self) -> list[str]:
        return [k for k in self.elements if k not in self.tried]

    @property
    def coverage(self) -> float:
        return len(self.tried & set(self.elements)) / len(self.elements) if self.elements else 1.0


class Transition(BaseModel):
    source: str
    target: str
    action: str
    count: int = 1


class AppMap(BaseModel):
    screens: dict[str, Screen] = Field(default_factory=dict)
    transitions: list[Transition] = Field(default_factory=list)
    visited_urls: set[str] = Field(default_factory=set)

    def reset_run_counters(self) -> None:
        for s in self.screens.values():
            s.run_visits = 0

    def record(self, obs: Observation) -> tuple[Screen, bool]:
        """Record a visit. Returns (screen, is_new_this_run)."""
        fp = obs.fingerprint
        screen = self.screens.get(fp)
        if screen is None:
            screen = Screen(fingerprint=fp, name=screen_name(obs.tree, obs.location), location=obs.location)
            self.screens[fp] = screen
        is_new = screen.run_visits == 0
        screen.visits += 1
        screen.run_visits += 1
        for el in actionable_elements(obs.tree):
            screen.elements.setdefault(element_key(el), el.name or el.role)
        if obs.url:
            self.visited_urls.add(_norm_url(obs.url))
            for el in iter_elements(obs.tree):
                href = el.extra.get("href")
                if href and not href.startswith(("#", "javascript:", "mailto:", "tel:")):
                    screen.links.add(_norm_url(urljoin(obs.url, href)))
        return screen, is_new

    def mark_tried(self, fingerprint: str, el: UIElement) -> None:
        s = self.screens.get(fingerprint)
        if s:
            s.tried.add(element_key(el))

    def is_tried(self, fingerprint: str, el: UIElement) -> bool:
        s = self.screens.get(fingerprint)
        return bool(s and element_key(el) in s.tried)

    def add_transition(self, source: str, target: str, action: str) -> None:
        if source == target:
            return
        for t in self.transitions:
            if t.source == source and t.target == target:
                t.count += 1
                return
        self.transitions.append(Transition(source=source, target=target, action=action[:80]))

    def unvisited_links(self, allowed: list[str] | None = None) -> list[str]:
        from qa_agent.safety import host_allowed

        out: list[str] = []
        for s in self.screens.values():
            for link in sorted(s.links):
                if link in self.visited_urls or link in out:
                    continue
                if allowed is not None and not host_allowed(link, allowed):
                    continue
                out.append(link)
        return out

    def summary(
        self, current_fp: str | None = None, allowed: list[str] | None = None, max_screens: int = 15
    ) -> str:
        lines = [f"Screens discovered: {len(self.screens)}"]
        ranked = sorted(self.screens.values(), key=lambda s: -s.first_seen)[:max_screens]
        for s in sorted(ranked, key=lambda s: s.first_seen):
            mark = " <- current" if s.fingerprint == current_fp else ""
            visited = "visited" if s.run_visits else "not visited this run"
            lines.append(
                f"- {s.name} ({s.location}) {visited}, {len(s.untried)}/{len(s.elements)} elements untried{mark}"
            )
        unvisited = self.unvisited_links(allowed)[:10]
        if unvisited:
            lines.append("Known links never opened: " + ", ".join(_short(u) for u in unvisited))
        return "\n".join(lines)

    def graph(self) -> dict[str, Any]:
        return {
            "nodes": [
                {
                    "id": s.fingerprint,
                    "name": s.name,
                    "location": s.location,
                    "visits": s.visits,
                    "coverage": round(s.coverage, 2),
                }
                for s in self.screens.values()
            ],
            "edges": [
                {"source": t.source, "target": t.target, "action": t.action, "count": t.count}
                for t in self.transitions
            ],
        }


def _norm_url(url: str) -> str:
    return url.split("#", 1)[0]


def _short(url: str) -> str:
    u = urlparse(url)
    return u.path + (f"?{u.query}" if u.query else "")
