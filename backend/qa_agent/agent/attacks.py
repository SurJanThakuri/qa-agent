"""Attack library: ways a tester tries to break things. Payloads are harmless probes only."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

from qa_agent.drivers.ui_tree import UIElement, iter_elements


@dataclass(frozen=True)
class Attack:
    id: str
    name: str
    description: str
    platforms: frozenset[str] = frozenset({"web", "android", "ios"})
    payloads: tuple[str, ...] = ()
    applies: Callable[[UIElement], bool] | None = field(default=None, compare=False)


def _is_text(e: UIElement) -> bool:
    return e.editable and e.extra.get("input_type") not in ("number", "range", "date", "checkbox")


def _is_number(e: UIElement) -> bool:
    t = (e.extra.get("input_type") or "").lower()
    lbl = e.name.lower()
    return (
        t == "number" or e.role == "spinbutton" or any(k in lbl for k in ("qty", "quantity", "amount", "age"))
    )


def _is_promo(e: UIElement) -> bool:
    s = f"{e.name} {e.extra.get('placeholder', '')} {e.extra.get('dom_id', '')}".lower()
    return e.editable and any(k in s for k in ("coupon", "promo", "voucher", "discount", "gift"))


LONG = "A" * 300
ATTACKS: list[Attack] = [
    Attack("empty_submit", "Empty submit", "Submit a form with required fields left empty."),
    Attack(
        "long_input", "Very long input", "Type a 300+ character string.", payloads=(LONG,), applies=_is_text
    ),
    Attack(
        "unicode",
        "Unicode / emoji / RTL",
        "Names and text with emoji, accents and right-to-left script.",
        payloads=("Ana 🚀 Łódź", "مرحبا بالعالم", "𝔘𝔫𝔦𝔠𝔬𝔡𝔢 ✨ ñandú"),
        applies=_is_text,
    ),
    Attack(
        "markup",
        "HTML / SQL-like strings",
        "Harmless markup and quote probes to check escaping.",
        payloads=("<b>bold</b><script>1</script>", "' OR '1'='1", 'Robert"); --'),
        applies=_is_text,
    ),
    Attack(
        "numbers",
        "Negative / zero / huge numbers",
        "Numeric fields with -1, 0, 1e9, decimals.",
        payloads=("-1", "0", "999999999", "1.5"),
        applies=_is_number,
    ),
    Attack(
        "promo_codes",
        "Common promo codes",
        "Try common/expired coupon codes and odd casing.",
        payloads=("WELCOME", "save10", "FREESHIP", "SAVE10 "),
        applies=_is_promo,
    ),
    Attack(
        "rapid_repeat",
        "Double tap / rapid repeat",
        "Tap a submit/add button several times quickly (repeat=3).",
    ),
    Attack("back_mid_flow", "Back mid-flow", "Press back in the middle of a multi-step flow, then continue."),
    Attack(
        "refresh_mid_flow", "Refresh mid-flow", "Reload the page mid-flow; is state kept?", frozenset({"web"})
    ),
    Attack(
        "rotate",
        "Rotate",
        "Rotate the device on forms and lists; is input kept?",
        frozenset({"android", "ios"}),
    ),
    Attack(
        "background_resume",
        "Background and resume",
        "Send the app to background for a few seconds and resume.",
        frozenset({"android", "ios"}),
    ),
    Attack("offline", "Offline mid-request", "Go offline, submit something, come back online."),
    Attack(
        "deep_link",
        "Deep link",
        "Open an inner page directly by URL (e.g. while logged out).",
        frozenset({"web"}),
    ),
]
ATTACKS_BY_ID = {a.id: a for a in ATTACKS}


def suggest_attacks(
    tree: list[UIElement], platform: str, tried: set[str] | None = None, limit: int = 5
) -> list[str]:
    """Short, concrete attack suggestions for the current screen (for the prompt)."""
    tried = tried or set()
    out: list[str] = []
    els = list(iter_elements(tree))
    editable = [e for e in els if e.editable]
    for a in ATTACKS:
        if platform not in a.platforms or a.id in tried:
            continue
        if a.applies is not None:
            targets = [e for e in editable if a.applies(e)]
            if not targets:
                continue
            t = targets[0]
            payload = a.payloads[0] if a.payloads else ""
            shown = payload if len(payload) < 40 else payload[:20] + f"…({len(payload)} chars)"
            out.append(f"{a.name}: try {shown!r} in [{t.id}] {t.name or t.role}")
        elif (
            a.id == "empty_submit"
            and editable
            or a.id in ("rapid_repeat",)
            and any(e.role == "button" for e in els)
            or a.id not in ("empty_submit", "rapid_repeat")
        ):
            out.append(f"{a.name}: {a.description}")
        if len(out) >= limit:
            break
    return out


PAYLOAD_PRIORITY = ["promo_codes", "numbers", "unicode", "markup", "long_input"]


def payloads_for(el: UIElement) -> list[str]:
    """Payloads for a field, most specific attack first and interleaved across attacks, so the first few tries
    cover different attack kinds (e.g. coupon: WELCOME, emoji, markup, long string, then the 2nd of each)."""
    lists = [
        list(ATTACKS_BY_ID[aid].payloads)
        for aid in PAYLOAD_PRIORITY
        if (a := ATTACKS_BY_ID[aid]).applies is not None and a.applies(el)
    ]
    out: list[str] = []
    for i in range(max((len(p) for p in lists), default=0)):
        out += [p[i] for p in lists if i < len(p)]
    return out
