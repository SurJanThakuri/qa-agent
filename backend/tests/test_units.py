"""Pure-logic unit tests: safety, findings, app map, attacks, UI tree."""

from __future__ import annotations

import pytest

from qa_agent.agent.app_map import AppMap
from qa_agent.agent.attacks import payloads_for, suggest_attacks
from qa_agent.drivers.base import (
    Observation,
    TapAction,
    TypeAction,
    describe_action,
    missing_capability,
    parse_action,
)
from qa_agent.drivers.ui_tree import Bounds, UIElement, render_compact, structure_fingerprint, tree_hash
from qa_agent.reporting.findings import (
    Finding,
    FindingStore,
    StepLike,
    build_repro_steps,
    parse_severity_filter,
    similar,
)
from qa_agent.safety import Redactor, destructive_match, host_allowed, resolve_placeholders


def el(id: str, role: str, label: str = "", **kw: object) -> UIElement:
    return UIElement(id=id, role=role, label=label, bounds=Bounds(x=0, y=0, width=10, height=10), **kw)  # type: ignore[arg-type]


# ---------------------------------------------------------------- safety


@pytest.mark.parametrize(
    "url,hosts,ok",
    [
        ("http://127.0.0.1:8765/cart.html", ["127.0.0.1:8765"], True),
        ("http://127.0.0.1:9999/", ["127.0.0.1:8765"], False),
        ("http://localhost/x", ["localhost"], True),
        ("https://shop.staging.example.com/", ["*.example.com"], True),
        ("https://example.com/", ["*.example.com"], True),
        ("https://evil.com/?next=example.com", ["*.example.com"], False),
        ("https://user@evil.com/", ["evil.org"], False),
        ("about:blank", [], True),
        ("data:text/html,hi", [], True),
        ("ftp://example.com", ["example.com"], False),
        ("https://www.google.com", ["http://127.0.0.1:8765"], False),
    ],
)
def test_host_allowed(url: str, hosts: list[str], ok: bool) -> None:
    assert host_allowed(url, hosts) is ok


def test_destructive_match() -> None:
    kws = ["delete", "pay", "confirm order", "unsubscribe"]
    assert destructive_match("Delete account", kws) == "delete"
    assert destructive_match("Pay now", kws) == "pay"
    assert destructive_match("CONFIRM   ORDER", kws) == "confirm order"
    assert destructive_match("Payment history", kws) is None  # word boundary
    assert destructive_match("Undelete", kws) is None
    assert destructive_match("", kws) is None


def test_placeholders_and_redaction(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("QA_PW", "hunter2!")
    assert resolve_placeholders("pw={{env:QA_PW}}", ["QA_PW"]) == "pw=hunter2!"
    assert resolve_placeholders("pw={{env:QA_PW}}", ["OTHER"]) == "pw={{env:QA_PW}}"
    assert resolve_placeholders("{{env:MISSING_X}}") == "{{env:MISSING_X}}"
    r = Redactor(["QA_PW"])
    assert r("typed hunter2! here") == "typed {{env:QA_PW}} here"
    assert r({"a": ["hunter2!", 3]}) == {"a": ["{{env:QA_PW}}", 3]}


# ---------------------------------------------------------------- actions


def test_actions_parse_and_capabilities() -> None:
    a = parse_action({"type": "tap", "element_id": "e3", "repeat": 2})
    assert isinstance(a, TapAction) and a.repeat == 2
    assert missing_capability(parse_action({"type": "rotate"}), {"back"}) == "rotate"
    assert missing_capability(parse_action({"type": "navigate", "url": "/x"}), {"navigate_url"}) is None
    tree = [el("e3", "button", "Add to cart")]
    assert describe_action(a, tree) == 'Tap the button "Add to cart" 2 times rapidly'
    assert describe_action(TypeAction(element_id="e3", text="x" * 100), tree).endswith(
        '(100 chars)" into the button "Add to cart"'
    )
    with pytest.raises(ValueError):
        parse_action({"type": "fly"})


# ---------------------------------------------------------------- ui tree


def test_tree_render_hash_fingerprint() -> None:
    t1 = [
        el("e1", "heading", "Cart"),
        el("e2", "textbox", "Qty", editable=True, value="1"),
        el("e3", "button", "Apply", clickable=True),
    ]
    t2 = [
        el("e1", "heading", "Cart"),
        el("e2", "textbox", "Qty", editable=True, value="5"),
        el("e3", "button", "Apply", clickable=True),
    ]
    text = render_compact(t1)
    assert '[e3] button "Apply"' in text and "value='1'" in text
    assert tree_hash(t1) != tree_hash(t2)
    assert structure_fingerprint(t1, "/cart.html") == structure_fingerprint(t2, "/cart.html")
    assert structure_fingerprint(t1, "/product.html?id=1") == structure_fingerprint(t1, "/product.html?id=4")
    assert structure_fingerprint(t1, "/a") != structure_fingerprint(t1, "/b")


# ---------------------------------------------------------------- findings


def test_finding_dedupe_and_known_issues() -> None:
    store = FindingStore(
        known_issues=[{"title": "Footer text has low contrast", "category": "accessibility"}]
    )
    f1 = Finding(title="Console error: x is undefined", category="functional", dedupe_key="console|x")
    f2 = Finding(
        title="Console error: x is undefined!",
        category="functional",
        dedupe_key="console|x",
        severity="major",
    )
    f3 = Finding(title="Total does not update", category="functional", screen_fingerprint="s1")
    f4 = Finding(
        title="Total does not update after qty change", category="functional", screen_fingerprint="s1"
    )
    f5 = Finding(title="Footer text has low contrast", category="accessibility")
    assert store.add(f1)[1] is True
    stored, new = store.add(f2)
    assert not new and stored is f1 and f1.occurrences == 2 and f1.severity == "major"
    assert store.add(f3)[1] is True
    assert store.add(f4)[1] is False  # similar title, same screen + category
    assert store.add(f5)[1] is False and store.suppressed == [f5]
    assert len(store.findings) == 2
    assert similar("Button 'Save' does nothing", "Button 'Save' does nothing")
    assert not similar("Broken image", "Slow request")


def test_severity_filter() -> None:
    assert parse_severity_filter("major+") == {"major", "critical"}
    assert parse_severity_filter("minor,trivial") == {"minor", "trivial"}


def test_repro_steps_minimal() -> None:
    steps = [
        StepLike(index=1, description='Tap the link "Old"', action_type="tap"),
        StepLike(index=2, description="Reset app state", action_type="reset", is_reset=True),
        StepLike(index=3, description='Type "{{env:U}}" into the textbox "Email"', action_type="type"),
        StepLike(index=4, description='Tap the button "Sign in"', action_type="tap"),
        StepLike(index=5, description="Wait 500 ms", action_type="wait"),
        StepLike(index=6, description='Tap the link "Products"', action_type="tap"),
        StepLike(index=7, description="Open URL /product.html?id=1", action_type="navigate"),
        StepLike(index=8, description='Tap the button "Save"', action_type="tap", ok=False),
        StepLike(index=9, description='Tap the button "Save for later"', action_type="tap"),
        StepLike(index=10, description="later", action_type="tap"),
    ]
    out = build_repro_steps(
        steps, finding_step=9, start_url="http://x/login.html", finding_title="Nothing happens"
    )
    assert out == [
        "1. Open http://x/login.html",
        '2. Type "{{env:U}}" into the textbox "Email"',
        '3. Tap the button "Sign in"',
        "4. Open URL /product.html?id=1",
        '5. Tap the button "Save for later"',
        "6. Observe: Nothing happens",
    ]


# ---------------------------------------------------------------- app map + attacks


def test_app_map_coverage_and_persistence() -> None:
    m = AppMap()
    t = [
        el("e1", "link", "Cart", clickable=True, extra={"href": "/cart.html"}),
        el("e2", "button", "Go", clickable=True),
    ]
    obs = Observation(platform="web", tree=t, url="http://h/products.html")
    s, new = m.record(obs)
    assert new and len(s.elements) == 2 and "http://h/cart.html" in m.unvisited_links()
    _, new2 = m.record(obs)
    assert not new2
    m.mark_tried(s.fingerprint, t[1])
    assert len(s.untried) == 1
    obs2 = Observation(platform="web", tree=[el("e1", "heading", "Your cart")], url="http://h/cart.html")
    s2, _ = m.record(obs2)
    m.add_transition(s.fingerprint, s2.fingerprint, "Tap Cart")
    assert m.unvisited_links() == []
    g = m.graph()
    assert len(g["nodes"]) == 2 and g["edges"][0]["action"] == "Tap Cart"
    restored = AppMap.model_validate_json(m.model_dump_json())
    restored.reset_run_counters()
    assert restored.screens[s.fingerprint].tried == s.tried
    _, again = restored.record(obs)
    assert again  # new for this run, but coverage kept
    assert "Screens discovered: 2" in m.summary()


def test_attacks() -> None:
    qty = el("e1", "spinbutton", "Quantity", editable=True, extra={"input_type": "number"})
    coupon = el("e2", "textbox", "Coupon", editable=True)
    name = el("e3", "textbox", "Display name", editable=True)
    assert "-1" in payloads_for(qty)
    assert "WELCOME" in payloads_for(coupon)
    assert any("🚀" in p for p in payloads_for(name))
    ideas = suggest_attacks([qty, coupon, name, el("e4", "button", "Save", clickable=True)], "web")
    assert any("Negative" in i for i in ideas)
    assert not any("Rotate" in i for i in suggest_attacks([name], "web", limit=20))
    assert any("Rotate" in i for i in suggest_attacks([name], "android", limit=20))
