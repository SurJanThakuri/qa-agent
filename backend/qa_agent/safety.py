"""Safety rails: allowed hosts, destructive-action detection, secret placeholders and redaction."""

from __future__ import annotations

import os
import re
from collections.abc import Callable, Iterable, Mapping
from typing import Any
from urllib.parse import urlparse

PLACEHOLDER = re.compile(r"\{\{\s*env:([A-Za-z_][A-Za-z0-9_]*)\s*\}\}")


# ----------------------------------------------------------------- allowed hosts


def host_allowed(url: str, allowed_hosts: Iterable[str]) -> bool:
    """True if ``url`` may be visited. Non-network schemes (about:, data:, blob:) are allowed.

    ``allowed_hosts`` entries may be ``host``, ``host:port`` or ``*.domain``.
    """
    u = urlparse(url)
    if u.scheme in ("about", "data", "blob", "chrome-error", ""):
        return u.scheme != "" or not u.netloc
    if u.scheme not in ("http", "https"):
        return False
    host = (u.hostname or "").lower()
    netloc = u.netloc.lower().rsplit("@", 1)[-1]
    for raw in allowed_hosts:
        pat = raw.strip().lower()
        if not pat:
            continue
        if "://" in pat:
            pat = urlparse(pat).netloc
        if pat.startswith("*."):
            suffix = pat[1:]
            if host.endswith(suffix) or host == pat[2:]:
                return True
        elif ":" in pat:
            if netloc == pat:
                return True
        elif host == pat:
            return True
    return False


# ------------------------------------------------------------ destructive guard


def destructive_match(text: str, keywords: Iterable[str]) -> str | None:
    """Return the matched keyword if ``text`` (element label/text) looks destructive."""
    low = " ".join(text.lower().split())
    if not low:
        return None
    for kw in keywords:
        k = kw.lower().strip()
        if k and re.search(r"(?<![a-z])" + re.escape(k) + r"(?![a-z])", low):
            return kw
    return None


# ------------------------------------------------------------ secrets


def resolve_placeholders(
    text: str,
    allowed_names: Iterable[str] | None = None,
    values: Mapping[str, str | Callable[[], str]] | None = None,
) -> str:
    """Replace ``{{env:NAME}}`` with the run's credential value, else the env value.

    ``values`` comes from the app's stored test logins (dashboards) and wins over ``os.environ``;
    a callable value (TOTP) is evaluated on every substitution so codes stay fresh.
    Unknown/unallowed names are left untouched.
    """
    allowed = set(allowed_names) if allowed_names is not None else None
    provided = values or {}

    def sub(m: re.Match[str]) -> str:
        name = m.group(1)
        if name in provided:
            v = provided[name]
            return str(v()) if callable(v) else v
        if allowed is not None and name not in allowed:
            return m.group(0)
        val = os.environ.get(name)
        return val if val is not None else m.group(0)

    return PLACEHOLDER.sub(sub, text)


class Redactor:
    """Scrubs secret values from any string / nested structure before it is persisted or displayed."""

    MASK = "[REDACTED]"

    def __init__(self, env_names: Iterable[str] = (), extra_values: Iterable[str] = ()) -> None:
        values: dict[str, str] = {}
        for name in env_names:
            v = os.environ.get(name)
            if v and len(v) >= 3:
                values[v] = f"{{{{env:{name}}}}}"
        for v in extra_values:
            if v and len(v) >= 3:
                values[v] = self.MASK
        for key in ("ANTHROPIC_API_KEY", "GITHUB_TOKEN", "QA_AGENT_GITHUB_TOKEN"):
            v = os.environ.get(key)
            if v and len(v) >= 8:
                values[v] = self.MASK
        # longest first so overlapping secrets are fully replaced
        self._values = sorted(values.items(), key=lambda kv: -len(kv[0]))

    def __call__(self, obj: Any) -> Any:
        return self.redact(obj)

    def redact(self, obj: Any) -> Any:
        if not self._values:
            return obj
        if isinstance(obj, str):
            for v, repl in self._values:
                if v in obj:
                    obj = obj.replace(v, repl)
            return obj
        if isinstance(obj, dict):
            return {k: self.redact(v) for k, v in obj.items()}
        if isinstance(obj, list):
            return [self.redact(v) for v in obj]
        if isinstance(obj, tuple):
            return tuple(self.redact(v) for v in obj)
        return obj
