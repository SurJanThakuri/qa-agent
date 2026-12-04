from __future__ import annotations

from pathlib import Path

import pytest

from qa_agent.config import AppConfig, WebConfig
from qa_agent.drivers.base import NavigateAction, TapAction, TypeAction
from qa_agent.drivers.ui_tree import iter_elements, render_compact
from qa_agent.drivers.web import WebDriver

pytestmark = pytest.mark.browser


def _app(url: str) -> AppConfig:
    return AppConfig(
        name="shop", web=WebConfig(base_url=url, start_path="/login.html", stability_timeout_ms=2500)
    )


def _find(obs, role: str, name: str):  # type: ignore[no-untyped-def]
    for el in iter_elements(obs.tree):
        if el.role == role and name.lower() in el.name.lower():
            return el
    raise AssertionError(f"{role} {name!r} not found in\n{render_compact(obs.tree)}")


async def test_web_driver_observes_and_acts(demo_url: str, tmp_path: Path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setenv("SHOP_PW", "password123")
    d = WebDriver(run_dir=tmp_path, secret_names=["SHOP_PW"])
    await d.start(_app(demo_url))
    try:
        obs = await d.observe()
        assert obs.screenshot and obs.screenshot[:4] == b"\x89PNG"
        email = _find(obs, "textbox", "Email")
        pw = _find(obs, "textbox", "Password")
        assert email.editable and email.id.startswith("e")
        # Secrets: placeholder is resolved by the driver, never shown in the tree
        assert (await d.act(TypeAction(element_id=email.id, text="test@shop.dev"))).ok
        assert (await d.act(TypeAction(element_id=pw.id, text="{{env:SHOP_PW}}"))).ok
        obs = await d.observe()
        pw_after = next(e for e in iter_elements(obs.tree) if e.id == pw.id)
        assert pw_after.value == "•" * 4
        res = await d.act(TapAction(element_id=_find(obs, "button", "Sign in").id))
        assert res.ok
        obs = await d.observe()
        assert obs.url and obs.url.endswith("/products.html")
        # BUG-02 overflow flagged, BUG-05 broken image flagged / 404 recorded
        assert any(e.extra.get("overflow") for e in iter_elements(obs.tree))
        assert any(n.status == 404 and "mouse-missing" in n.url for n in obs.network)
        # spinner for the slow endpoint is visible (BUG-03)
        assert any(e.extra.get("busy") for e in iter_elements(obs.tree))
        # product page -> console TypeError (BUG-04)
        res = await d.act(NavigateAction(url="/product.html?id=1"))
        assert res.ok and res.navigated
        obs = await d.observe()
        assert any("length" in log.text for log in obs.logs if log.level == "error"), obs.logs
        # allowed hosts enforced
        res = await d.act(NavigateAction(url="https://example.com/"))
        assert not res.ok and "allowed_hosts" in (res.error or "")
        # profile: phone input without a label is flagged (BUG-12)
        await d.act(NavigateAction(url="/profile.html"))
        obs = await d.observe()
        assert any(
            e.extra.get("dom_id") == "phone" and e.extra.get("missing_label") for e in iter_elements(obs.tree)
        )
        assert obs.fingerprint and obs.tree_hash
        await d.reset()
        obs = await d.observe(screenshot=False)
        assert obs.url and obs.url.endswith("/login.html")
    finally:
        await d.stop()
    art = await d.collect_artifacts(tmp_path)
    assert art.har and art.har.exists()
    assert art.video and art.video.exists()
