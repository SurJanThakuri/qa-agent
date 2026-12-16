"""Global settings (env / .env) and per-app configuration models."""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[2]

Platform = Literal["web", "android", "ios"]
PLATFORMS: tuple[Platform, ...] = ("web", "android", "ios")
SUPPORTED_PLATFORMS: tuple[Platform, ...] = ("web", "android")
Severity = Literal["critical", "major", "minor", "trivial"]
SEVERITY_ORDER: dict[str, int] = {"critical": 4, "major": 3, "minor": 2, "trivial": 1}

DEFAULT_DESTRUCTIVE_KEYWORDS = [
    "delete",
    "remove account",
    "pay",
    "purchase",
    "buy now",
    "confirm order",
    "place order",
    "transfer",
    "unsubscribe",
    "deactivate",
    "close account",
    "cancel subscription",
    "wipe",
    "erase",
]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="QA_AGENT_",
        env_file=(str(REPO_ROOT / ".env"), ".env"),
        extra="ignore",
    )

    data_dir: Path = REPO_ROOT / "data"
    runs_dir: Path = REPO_ROOT / "runs"
    database_url: str = ""
    model: str = "claude-opus-5-5"
    effort: Literal["low", "medium", "high", "xhigh", "max"] = "low"
    # auto: Anthropic when a key is present, else OpenRouter when a key is present, else heuristic (offline)
    llm: Literal["auto", "anthropic", "openrouter", "heuristic", "mock"] = "auto"
    max_concurrent_runs: int = 2
    default_max_steps: int = 60
    default_max_minutes: float = 15.0
    default_max_cost_usd: float = 2.0
    fail_on_severity: Severity = "major"
    test_cases_dir: Path = REPO_ROOT / "test_cases"
    configs_dir: Path = REPO_ROOT / "configs"
    frontend_dist: Path = REPO_ROOT / "frontend" / "dist"
    headless: bool = True
    stuck_loading_seconds: float = 5.0
    appium_url: str = "http://127.0.0.1:4723"
    theme: Literal["system", "light", "dark"] = "system"
    # Comma-separated extra CORS origins (in addition to localhost dev origins). Use "*" only for trusted local use.
    cors_origins: str = ""
    # Optional API token. When set, /api (except /api/health) and WS require it (Bearer or X-QA-Agent-Token / ?token=).
    api_token: str = ""
    # Requests arriving on this machine's own loopback host (Host: 127.0.0.1/localhost, not proxied) skip the
    # token, so the local desktop app never asks for it. Tunnel/hosted traffic still needs it.
    token_local_bypass: bool = True
    # Stored by the dashboard (data/settings.json). Environment ANTHROPIC_API_KEY also works.
    anthropic_api_key: str = ""
    # OpenRouter (OpenAI-compatible). Free models end with ":free" on https://openrouter.ai/models
    openrouter_api_key: str = ""
    openrouter_base_url: str = "https://openrouter.ai/api/v1"
    openrouter_model: str = "meta-llama/llama-3.3-8b-instruct:free"

    @property
    def db_url(self) -> str:
        if self.database_url:
            return self.database_url
        return f"sqlite:///{(self.data_dir / 'qa_agent.db').as_posix()}"

    @property
    def env_api_key(self) -> str:
        return os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN") or ""

    @property
    def anthropic_key_present(self) -> bool:
        return bool(self.anthropic_api_key.strip() or self.env_api_key)

    @property
    def anthropic_key_source(self) -> Literal["settings", "env", "none"]:
        if self.anthropic_api_key.strip():
            return "settings"
        if self.env_api_key.strip():
            return "env"
        return "none"

    @property
    def anthropic_key_hint(self) -> str:
        """Last 4 chars only, for 'is this the key I expect?' checks. Never the full key."""
        key = self.anthropic_api_key.strip() or self.env_api_key.strip()
        if not key:
            return ""
        return f"…{key[-4:]}" if len(key) >= 8 else "set"

    @property
    def openrouter_key_present(self) -> bool:
        return bool(self.openrouter_api_key.strip() or os.environ.get("OPENROUTER_API_KEY", "").strip())

    @property
    def openrouter_key_source(self) -> Literal["settings", "env", "none"]:
        if self.openrouter_api_key.strip():
            return "settings"
        if os.environ.get("OPENROUTER_API_KEY", "").strip():
            return "env"
        return "none"

    @property
    def openrouter_key_hint(self) -> str:
        key = self.openrouter_api_key.strip() or os.environ.get("OPENROUTER_API_KEY", "").strip()
        if not key:
            return ""
        return f"…{key[-4:]}" if len(key) >= 8 else "set"

    @property
    def effective_openrouter_key(self) -> str:
        return self.openrouter_api_key.strip() or os.environ.get("OPENROUTER_API_KEY", "").strip()

    @property
    def effective_llm(self) -> str:
        if self.llm == "auto":
            if self.anthropic_key_present:
                return "anthropic"
            if self.openrouter_key_present:
                return "openrouter"
            return "heuristic"
        return self.llm


@lru_cache
def get_settings() -> Settings:
    _load_dotenv()
    s = Settings()
    s.data_dir.mkdir(parents=True, exist_ok=True)
    s.runs_dir.mkdir(parents=True, exist_ok=True)
    _apply_overrides(s)
    return s


# Settings that can be changed from the dashboard; persisted in <data_dir>/settings.json (env stays the default).
OVERRIDABLE = (
    "model",
    "effort",
    "llm",
    "default_max_steps",
    "default_max_minutes",
    "default_max_cost_usd",
    "fail_on_severity",
    "theme",
    # Set from the dashboard (Settings -> AI model key); stored in <data_dir>/settings.json.
    "anthropic_api_key",
    "openrouter_api_key",
    "openrouter_base_url",
    "openrouter_model",
)


def _overrides_path(s: Settings) -> Path:
    return s.data_dir / "settings.json"


def _apply_overrides(s: Settings) -> None:
    import json

    p = _overrides_path(s)
    if not p.exists():
        return
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return
    update_settings(data, persist=False, settings=s)


def update_settings(
    changes: dict[str, object], persist: bool = True, settings: Settings | None = None
) -> Settings:
    """Validate and apply dashboard overrides (unknown keys are ignored)."""
    import json

    s = settings or get_settings()
    clean = {k: v for k, v in changes.items() if k in OVERRIDABLE and v is not None}
    merged = Settings.model_validate({**s.model_dump(), **clean})
    for k in clean:
        setattr(s, k, getattr(merged, k))
    if persist:
        p = _overrides_path(s)
        current: dict[str, object] = {}
        if p.exists():
            try:
                current = json.loads(p.read_text(encoding="utf-8"))
            except ValueError:
                current = {}
        current.update({k: getattr(s, k) for k in clean})
        p.write_text(json.dumps(current, indent=2), encoding="utf-8")
    return s


def _load_dotenv() -> None:
    try:
        from dotenv import load_dotenv
    except ImportError:  # pragma: no cover
        return
    for p in (REPO_ROOT / ".env", Path.cwd() / ".env"):
        if p.exists():
            load_dotenv(p, override=False)


# ---------------------------------------------------------------- app config


class Viewport(BaseModel):
    width: int = 1280
    height: int = 800


class WebConfig(BaseModel):
    base_url: str
    allowed_hosts: list[str] = Field(default_factory=list)
    start_path: str = "/"
    viewport: Viewport = Field(default_factory=Viewport)
    browser: Literal["chromium", "firefox", "webkit"] = "chromium"
    stability_quiet_ms: int = 350
    stability_timeout_ms: int = 3000

    @field_validator("base_url")
    @classmethod
    def _strip(cls, v: str) -> str:
        return v.rstrip("/")


class AndroidConfig(BaseModel):
    apk_path: str | None = None
    package: str
    activity: str | None = None
    device_name: str = "emulator-5554"
    platform_version: str | None = None
    appium_url: str | None = None
    no_reset: bool = False
    slow_transition_ms: int = 2500


class IOSConfig(BaseModel):
    bundle_id: str | None = None
    app_path: str | None = None
    device_name: str | None = None


class TestAccount(BaseModel):
    __test__ = False  # not a pytest class
    name: str
    # identifier kind for prompts ("log in with the email in {{env:...}}")
    identifier_kind: Literal["email", "username", "phone"] | None = None
    username_env: str | None = None
    password_env: str | None = None
    otp_env: str | None = None
    # login: reuse the account; signup: create a new one per run (identifier may be a pattern)
    mode: Literal["login", "signup"] = "login"
    description: str = ""


class DestructiveRules(BaseModel):
    keywords: list[str] = Field(default_factory=lambda: list(DEFAULT_DESTRUCTIVE_KEYWORDS))
    # ask: pause and ask in the dashboard; skip: refuse the action; allow: no guard (staging override)
    mode: Literal["ask", "skip", "allow"] = "ask"
    approval_timeout_s: float = 300.0


class Budgets(BaseModel):
    max_steps: int = 60
    max_minutes: float = 15.0
    max_cost_usd: float = 2.0


class AppConfig(BaseModel):
    name: str
    description: str = ""
    platforms: list[Platform] = Field(default_factory=lambda: list[Platform](["web"]))
    web: WebConfig | None = None
    android: AndroidConfig | None = None
    ios: IOSConfig | None = None
    test_accounts: list[TestAccount] = Field(default_factory=list)
    destructive: DestructiveRules = Field(default_factory=DestructiveRules)
    budgets: Budgets = Field(default_factory=Budgets)
    app_version: str | None = None
    known_issues: list[str] = Field(default_factory=list)
    notes: str = ""

    def secret_env_names(self) -> list[str]:
        names: list[str] = []
        for acct in self.test_accounts:
            names += [n for n in (acct.username_env, acct.password_env, acct.otp_env) if n]
        return names

    def allowed_hosts(self) -> list[str]:
        if not self.web:
            return []
        hosts = list(self.web.allowed_hosts)
        from urllib.parse import urlparse

        base = urlparse(self.web.base_url)
        if base.netloc and base.netloc not in hosts and base.hostname not in hosts:
            hosts.append(base.netloc)
        return hosts


def load_app_config(path: str | Path) -> AppConfig:
    data = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    return AppConfig.model_validate(data)
