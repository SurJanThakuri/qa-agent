"""Normalized, platform-independent UI tree.

Every driver converts its native tree (DOM, UIAutomator XML, later XCUITest XML) into ``UIElement``s.
Element ids (``e1``, ``e2``…) are only stable within a single observation.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Iterable, Iterator
from typing import Any

from pydantic import BaseModel, Field


class Bounds(BaseModel):
    x: float = 0
    y: float = 0
    width: float = 0
    height: float = 0

    @property
    def center(self) -> tuple[float, float]:
        return (self.x + self.width / 2, self.y + self.height / 2)

    @property
    def area(self) -> float:
        return max(self.width, 0) * max(self.height, 0)


class UIElement(BaseModel):
    id: str
    role: str
    label: str = ""
    text: str = ""
    value: str | None = None
    bounds: Bounds = Field(default_factory=Bounds)
    enabled: bool = True
    focused: bool = False
    clickable: bool = False
    editable: bool = False
    children: list[UIElement] = Field(default_factory=list)
    # platform-specific details (tag, href, resource_id, xpath, img_broken, overflow, ...). Not shown to the LLM
    # except for a few whitelisted keys.
    extra: dict[str, Any] = Field(default_factory=dict)

    @property
    def actionable(self) -> bool:
        return self.enabled and (self.clickable or self.editable)

    @property
    def name(self) -> str:
        return self.label or self.text


INTERACTIVE_ROLES = {
    "button",
    "link",
    "textbox",
    "checkbox",
    "radio",
    "combobox",
    "switch",
    "menuitem",
    "tab",
    "slider",
    "searchbox",
    "spinbutton",
    "option",
}


def iter_elements(tree: Iterable[UIElement]) -> Iterator[UIElement]:
    for el in tree:
        yield el
        yield from iter_elements(el.children)


def find_element(tree: Iterable[UIElement], element_id: str) -> UIElement | None:
    for el in iter_elements(tree):
        if el.id == element_id:
            return el
    return None


def actionable_elements(tree: Iterable[UIElement]) -> list[UIElement]:
    return [e for e in iter_elements(tree) if e.actionable]


_LLM_EXTRA_KEYS = ("href", "input_type", "placeholder", "checked", "busy", "resource_id")


def _clip(s: str, n: int) -> str:
    s = " ".join(s.split())
    return s if len(s) <= n else s[: n - 1] + "…"


def render_compact(tree: list[UIElement], max_lines: int = 220, max_text: int = 80) -> str:
    """Compact indented text rendering for the LLM: ``[e3] button "Add to cart"``."""
    lines: list[str] = []

    def walk(els: list[UIElement], depth: int) -> None:
        for el in els:
            if len(lines) >= max_lines:
                return
            parts = [f"{'  ' * depth}[{el.id}] {el.role}"]
            if el.label:
                parts.append(f'"{_clip(el.label, max_text)}"')
            if el.text and el.text != el.label:
                parts.append(f"text={_clip(el.text, max_text)!r}")
            if el.value is not None and el.editable:
                parts.append(f"value={_clip(el.value, 40)!r}")
            flags = []
            if not el.enabled:
                flags.append("disabled")
            if el.focused:
                flags.append("focused")
            if el.editable:
                flags.append("editable")
            elif el.clickable and el.role not in ("button", "link"):
                flags.append("clickable")
            for k in _LLM_EXTRA_KEYS:
                v = el.extra.get(k)
                if v not in (None, "", False):
                    flags.append(f"{k}={_clip(str(v), 50)}")
            if flags:
                parts.append("(" + ", ".join(flags) + ")")
            lines.append(" ".join(parts))
            walk(el.children, depth + 1)

    walk(tree, 0)
    total = sum(1 for _ in iter_elements(tree))
    if total > len(lines):
        lines.append(f"… ({total - len(lines)} more elements omitted)")
    return "\n".join(lines)


def tree_hash(tree: list[UIElement]) -> str:
    """Hash of everything visible: roles, labels, texts, values, enabled state."""
    h = hashlib.sha1()
    for el in iter_elements(tree):
        h.update(f"{el.role}|{el.label}|{el.text}|{el.value}|{el.enabled}|{el.extra.get('busy')}\n".encode())
    return h.hexdigest()[:16]


_NUM = re.compile(r"\d+([.,]\d+)?")


def _norm(s: str) -> str:
    return _NUM.sub("#", s.strip().lower())[:40]


def structure_fingerprint(tree: list[UIElement], location: str = "") -> str:
    """Screen identity: location (path / activity) + structure of interactive elements and headings.

    Dynamic content (numbers, values, free text) is normalized away so the same screen with different data
    maps to the same fingerprint.
    """
    h = hashlib.sha1()
    h.update(_normalize_location(location).encode())
    for el in iter_elements(tree):
        if el.role in INTERACTIVE_ROLES or el.role in ("heading", "dialog", "navigation", "form"):
            key = el.label if el.role in ("button", "tab", "dialog") else el.role
            h.update(f"{el.role}:{_norm(key)}\n".encode())
    return h.hexdigest()[:12]


_QUERY_ID = re.compile(r"=(\d+)")


def _normalize_location(location: str) -> str:
    # product.html?id=3 and product.html?id=4 are the same screen
    loc = location.split("#", 1)[0]
    return _QUERY_ID.sub("=#", loc)


def screen_name(tree: list[UIElement], location: str) -> str:
    """Human-friendly screen name: first heading, else the location tail."""
    for el in iter_elements(tree):
        if el.role == "heading" and el.name:
            return _clip(el.name, 40)
    tail = location.rstrip("/").rsplit("/", 1)[-1] or location
    return _clip(tail or "screen", 40)
