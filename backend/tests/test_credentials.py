"""Test logins: pattern expansion, placeholder resolution, masking and the dashboard API."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from qa_agent import credentials
from qa_agent.safety import resolve_placeholders

REPO = Path(__file__).resolve().parents[2]


class FakeCred:
    def __init__(self, **kw: Any) -> None:
        self.id = kw.get("id", "abc123def")
        self.name = kw.get("name", "default")
        self.identifier_kind = kw.get("identifier_kind", "email")
        self.identifier = kw.get("identifier", "qa@shop.dev")
        self.secret_kind = kw.get("secret_kind", "password")
        self.secret = kw.get("secret", "hunter2")
        self.mode = kw.get("mode", "login")
        self.notes = kw.get("notes", "")


# ------------------------------------------------------------------ unit


def test_slug_and_env_names() -> None:
    assert credentials.slug("Primary Buyer!") == "PRIMARY_BUYER"
    cred = FakeCred(name="Primary Buyer")
    names = credentials.env_names(cred)
    assert names.identifier == "QA_CRED_PRIMARY_BUYER_ABC123_IDENTIFIER"
    assert names.password == "QA_CRED_PRIMARY_BUYER_ABC123_PASSWORD"
    assert names.otp is None
    otp = credentials.env_names(FakeCred(secret_kind="otp", secret="123456"))
    assert otp.password is None
    assert otp.otp == "QA_CRED_DEFAULT_ABC123_OTP"


def test_expand_patterns() -> None:
    run = "abcdef1234567890"
    out = credentials.expand("qa+{run}@shop.dev", run)
    assert out.startswith("qa+abcdef1234@shop.dev")
    rand = credentials.expand("+1555{rand}", run)
    assert len(rand) == 11 and rand[5:].isdigit()
    today = credentials.expand("qa_{date}", run)
    assert len(today) == 11 and today[3:].isdigit()


def test_login_secrets() -> None:
    secrets = credentials.build_run_secrets([FakeCred()], run_id="run1")
    names = credentials.env_names(FakeCred())
    assert secrets.values[names.identifier] == "qa@shop.dev"
    assert secrets.values[names.password] == "hunter2"


def test_signup_expands_identifier_and_generates_password() -> None:
    cred = FakeCred(mode="signup", identifier="qa+{run}@shop.dev", secret="")
    secrets = credentials.build_run_secrets([cred], run_id="abcdef123456")
    names = credentials.env_names(cred)
    assert secrets.values[names.identifier] == "qa+abcdef1234@shop.dev"
    assert str(secrets.values[names.password]).startswith("Qa!")


def test_totp_is_regenerated_per_substitution() -> None:
    cred = FakeCred(secret_kind="totp", secret="JBSWY3DPEHPK3PXPJBSWY3DPEHPK3PXP")
    secrets = credentials.build_run_secrets([cred], run_id="run1")
    names = credentials.env_names(cred)
    first = resolve_placeholders(f"{{{{env:{names.otp}}}}}", None, secrets.values)
    assert first.isdigit() and len(first) == 6
    second = resolve_placeholders(f"{{{{env:{names.otp}}}}}", None, secrets.values)
    assert second.isdigit()


def test_resolve_prefers_run_values_over_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("QA_USER", "from-env")
    assert resolve_placeholders("{{env:QA_USER}}") == "from-env"
    assert resolve_placeholders("{{env:QA_USER}}", ["QA_USER"], {"QA_USER": "from-app"}) == "from-app"
    # callables are evaluated at substitution time
    assert resolve_placeholders("{{env:CODE}}", None, {"CODE": lambda: "999111"}) == "999111"


def test_masking() -> None:
    assert credentials.mask_identifier("email", "tester@shop.dev") == "te***@shop.dev"
    assert credentials.mask_identifier("phone", "+15551234567").endswith("67")
    assert credentials.mask_identifier("username", "qa-bot-1") == "qa***"
    assert credentials.is_pattern("qa+{run}@shop.dev") is True
    assert credentials.is_pattern("qa@shop.dev") is False


def test_to_test_accounts_marks_signup() -> None:
    account = credentials.to_test_accounts([FakeCred(mode="signup", name="fresh")])[0]
    assert account.mode == "signup"
    assert account.identifier_kind == "email"
    assert account.username_env.endswith("_IDENTIFIER")


# ------------------------------------------------------------------ API


@pytest.fixture()
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    monkeypatch.setenv("QA_AGENT_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("QA_AGENT_RUNS_DIR", str(tmp_path / "runs"))
    monkeypatch.setenv("QA_AGENT_TEST_CASES_DIR", str(REPO / "test_cases"))
    monkeypatch.setenv("QA_AGENT_FRONTEND_DIST", str(tmp_path / "no-frontend"))
    monkeypatch.setenv("QA_AGENT_LLM", "heuristic")
    monkeypatch.setenv("QA_AGENT_API_TOKEN", "")
    from qa_agent.config import get_settings
    from qa_agent.db.session import get_engine

    get_settings.cache_clear()
    get_engine.cache_clear()
    from qa_agent.api.app import create_app

    with TestClient(create_app()) as c:
        yield c
    get_settings.cache_clear()
    get_engine.cache_clear()


def make_app(client: TestClient) -> str:
    r = client.post(
        "/api/apps",
        json={
            "name": "shop",
            "platforms": ["web"],
            "web": {"base_url": "http://127.0.0.1:8765"},
        },
    )
    assert r.status_code == 201, r.text
    return str(r.json()["id"])


def test_credential_crud_never_echoes_secrets(client: TestClient) -> None:
    app_id = make_app(client)
    secret = "S3cr3t-passw0rd"
    r = client.post(
        f"/api/apps/{app_id}/credentials",
        json={
            "name": "primary",
            "identifier_kind": "email",
            "identifier": "tester@shop.dev",
            "secret_kind": "password",
            "secret": secret,
            "mode": "login",
        },
    )
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["identifier_masked"] == "te***@shop.dev"
    assert body["has_secret"] is True
    assert secret not in r.text and "tester@shop.dev" not in r.text
    assert body["placeholders"]["password"].endswith("_PASSWORD")

    listed = client.get(f"/api/apps/{app_id}/credentials")
    assert listed.status_code == 200
    assert len(listed.json()) == 1
    assert secret not in listed.text

    # updating without a secret keeps the stored one
    upd = client.put(
        f"/api/apps/{app_id}/credentials/{body['id']}", json={"name": "primary-2", "identifier": ""}
    )
    assert upd.status_code == 200
    assert upd.json()["name"] == "primary-2"
    assert upd.json()["identifier_masked"] == "te***@shop.dev"
    assert upd.json()["has_secret"] is True

    assert client.delete(f"/api/apps/{app_id}/credentials/{body['id']}").status_code == 204
    assert client.get(f"/api/apps/{app_id}/credentials").json() == []


def test_credential_validation_and_uniqueness(client: TestClient) -> None:
    app_id = make_app(client)
    ok = {"name": "a", "identifier_kind": "email", "identifier": "a@shop.dev"}
    assert client.post(f"/api/apps/{app_id}/credentials", json=ok).status_code == 201
    assert client.post(f"/api/apps/{app_id}/credentials", json=ok).status_code == 409
    assert (
        client.post(
            f"/api/apps/{app_id}/credentials",
            json={"name": "b", "identifier_kind": "pigeon", "identifier": "x"},
        ).status_code
        == 422
    )
    assert client.post(f"/api/apps/{app_id}/credentials", json={"name": "c"}).status_code == 422


def test_signup_account_reaches_the_agent_config(client: TestClient) -> None:
    from qa_agent.db import repo
    from qa_agent.db.models import App
    from qa_agent.db.session import db_session

    app_id = make_app(client)
    client.post(
        f"/api/apps/{app_id}/credentials",
        json={
            "name": "fresh",
            "mode": "signup",
            "identifier_kind": "email",
            "identifier": "qa+{run}@shop.dev",
            "secret_kind": "password",
            "secret": "Passw0rd!1",
        },
    )
    with db_session() as s:
        app = s.get(App, app_id)
        assert app is not None
        cfg = repo.app_config(app, s)
    accounts = [a for a in cfg.test_accounts if a.name == "fresh"]
    assert accounts and accounts[0].mode == "signup"
    assert accounts[0].username_env in cfg.secret_env_names()
