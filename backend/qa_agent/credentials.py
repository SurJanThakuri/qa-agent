"""Test logins: per-app credentials entered in the dashboard and handed to the agent as placeholders.

The model never sees a real value. It sees ``{{env:QA_CRED_..._IDENTIFIER}}`` and friends, and the
driver swaps in the value at typing time. Two account modes are supported:

* ``login``  - an existing account; values are used as-is.
* ``signup`` - the agent creates the account itself; ``identifier`` is a pattern expanded per run
  (``{run}``, ``{rand}``, ``{ts}``, ``{date}``) so every run registers a brand-new user.

Password secrets may be omitted for signup accounts, in which case a random one is generated.
TOTP secrets stay a callable so a fresh 6-digit code is produced each time it is typed.
"""

from __future__ import annotations

import re
import secrets as random_secrets
import time
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any, Literal

IdentifierKind = Literal["email", "username", "phone"]
SecretKind = Literal["password", "otp", "totp"]
AccountMode = Literal["login", "signup"]

IDENTIFIER_KINDS: tuple[IdentifierKind, ...] = ("email", "username", "phone")
SECRET_KINDS: tuple[SecretKind, ...] = ("password", "otp", "totp")
ACCOUNT_MODES: tuple[AccountMode, ...] = ("login", "signup")

SecretValue = str | Callable[[], str]
SecretValues = Mapping[str, SecretValue]

_PLACEHOLDER = re.compile(r"\{([a-z]+)\}")
_SLUG = re.compile(r"[^A-Za-z0-9]+")


def slug(name: str) -> str:
    return (_SLUG.sub("_", name).strip("_").upper() or "ACCOUNT")[:40]


@dataclass(frozen=True)
class EnvNames:
    prefix: str
    identifier: str
    password: str | None
    otp: str | None

    def all(self) -> list[str]:
        return [n for n in (self.identifier, self.password, self.otp) if n]


def env_names(cred: Any, prefix: str | None = None) -> EnvNames:
    """Placeholder names for a credential row (``QA_CRED_<NAME>_<ID>_IDENTIFIER`` etc)."""
    prefix = prefix or f"QA_CRED_{slug(cred.name)}_{cred.id[:6].upper()}"
    secret_kind = _secret_kind(cred)
    return EnvNames(
        prefix=prefix,
        identifier=f"{prefix}_IDENTIFIER",
        password=f"{prefix}_PASSWORD" if secret_kind == "password" else None,
        otp=f"{prefix}_OTP" if secret_kind in ("otp", "totp") else None,
    )


def _secret_kind(cred: Any) -> str:
    kind = str(getattr(cred, "secret_kind", "password") or "password")
    return kind if kind in SECRET_KINDS else "password"


def _identifier_kind(cred: Any) -> str:
    kind = str(getattr(cred, "identifier_kind", "email") or "email")
    return kind if kind in IDENTIFIER_KINDS else "email"


def _mode(cred: Any) -> str:
    mode = str(getattr(cred, "mode", "login") or "login")
    return mode if mode in ACCOUNT_MODES else "login"


def expand(pattern: str, run_id: str) -> str:
    """Expand a signup identifier pattern for one run."""
    today = time.strftime("%Y%m%d")

    def sub(m: re.Match[str]) -> str:
        key = m.group(1)
        if key == "run":
            return re.sub(r"[^a-z0-9]", "", run_id.lower())[:10]
        if key == "rand":
            return f"{random_secrets.randbelow(10**6):06d}"
        if key == "hex":
            return random_secrets.token_hex(3)
        if key == "ts":
            return str(int(time.time()))
        if key == "date":
            return today
        return m.group(0)

    return _PLACEHOLDER.sub(sub, pattern)


def totp_code(seed: str) -> Callable[[], str]:
    """Current TOTP code; resolved at typing time so long runs do not use a stale code."""

    def _now() -> str:
        try:
            import pyotp
        except ImportError:  # pragma: no cover - dependency is declared
            return ""
        clean = seed.replace(" ", "").strip()
        if not clean:
            return ""
        return pyotp.TOTP(clean).now()

    return _now


@dataclass
class RunSecrets:
    """Placeholder name -> value for one run (a value may be callable for TOTP)."""

    values: dict[str, SecretValue] = field(default_factory=dict)

    def __bool__(self) -> bool:
        return bool(self.values)

    @property
    def names(self) -> list[str]:
        return list(self.values)

    def plain_values(self) -> list[str]:
        """Only the literal secrets, for the redactor (generated codes are not scrubbed)."""
        return [v for v in self.values.values() if isinstance(v, str) and len(v) >= 3]


def active_env_names(cred: Any) -> EnvNames:
    """Placeholders that will actually have a value at run time (empty secrets are not advertised)."""
    names = env_names(cred)
    kind, mode = _secret_kind(cred), _mode(cred)
    secret = str(getattr(cred, "secret", "") or "")
    password = names.password if kind == "password" and (secret or mode == "signup") else None
    otp = names.otp if kind in ("otp", "totp") and secret else None
    return EnvNames(prefix=names.prefix, identifier=names.identifier, password=password, otp=otp)


def build_run_secrets(creds: Iterable[Any], run_id: str) -> RunSecrets:
    """Resolve every stored credential into the placeholders this run will use."""
    out = RunSecrets()
    for cred in creds:
        names = active_env_names(cred)
        kind, mode = _secret_kind(cred), _mode(cred)
        identifier = str(getattr(cred, "identifier", "") or "")
        if mode == "signup":
            identifier = expand(identifier, run_id) if identifier else ""
        if identifier:
            out.values[names.identifier] = identifier
        secret = str(getattr(cred, "secret", "") or "")
        if kind == "password" and names.password:
            if not secret and mode == "signup":
                secret = f"Qa!{random_secrets.token_hex(4)}1"
            if secret:
                out.values[names.password] = secret
        elif kind == "otp" and names.otp and secret:
            out.values[names.otp] = expand(secret, run_id)
        elif kind == "totp" and names.otp and secret:
            out.values[names.otp] = totp_code(secret)
    return out


# ------------------------------------------------------------------ display


def mask_identifier(kind: str, value: str) -> str:
    """Enough to recognise the account, never the whole value."""
    if not value:
        return ""
    if kind == "email" and "@" in value:
        local, _, domain = value.partition("@")
        head = local[:2] if len(local) > 2 else local[:1]
        return f"{head}***@{domain}"
    if kind == "phone":
        digits = re.sub(r"\D", "", value)
        tail = digits[-2:] if len(digits) >= 2 else digits
        return f"{value[:3].strip()}***{tail}"
    head = value[:2] if len(value) > 2 else value[:1]
    return f"{head}***"


def mask_secret(value: str) -> str:
    return "•" * min(len(value), 8) if value else ""


def is_pattern(value: str) -> bool:
    return bool(_PLACEHOLDER.search(value or ""))


def to_test_accounts(creds: Iterable[Any]) -> list[Any]:
    """Synthesize ``AppConfig.test_accounts`` entries so prompts/redaction know the placeholders."""
    from qa_agent.config import TestAccount

    accounts = []
    for cred in creds:
        names = active_env_names(cred)
        accounts.append(
            TestAccount(
                name=str(getattr(cred, "name", "default")),
                identifier_kind=_identifier_kind(cred),  # type: ignore[arg-type]
                username_env=names.identifier,
                password_env=names.password,
                otp_env=names.otp,
                mode=_mode(cred),  # type: ignore[arg-type]
                description=str(getattr(cred, "notes", "") or ""),
            )
        )
    return accounts
