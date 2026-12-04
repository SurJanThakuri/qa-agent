"""HeuristicLLM: an offline, rule-based tester that speaks the same tool protocol as the real LLM.

It is coverage-guided (untried elements and unvisited links first), applies the attack library to inputs, logs in
with configured test accounts, and can execute simple plain-English scripted steps ("Click \"Add to cart\"",
"Enter \"SAVE10\" into Coupon", "Open /cart.html", expectations with quoted text). It cannot make semantic
judgments, so findings come from the deterministic oracles. Used without an API key, for demos and tests.
"""

from __future__ import annotations

import random
import re
from typing import Any

from qa_agent.agent.app_map import element_key
from qa_agent.agent.attacks import payloads_for
from qa_agent.agent.llm import LLMRequest, LLMResponse, ToolCall
from qa_agent.config import DEFAULT_DESTRUCTIVE_KEYWORDS
from qa_agent.drivers.ui_tree import UIElement, iter_elements
from qa_agent.safety import destructive_match

SUBMIT_WORDS = re.compile(
    r"\b(sign in|log ?in|submit|save|apply|continue|place order|search|send|next|ok)\b", re.I
)
DEFAULT_TEXT = "Ana 🚀 Łódź"


def _act(action: dict[str, Any], reasoning: str) -> ToolCall:
    return ToolCall(id="h", name="perform_action", input={"action": action, "reasoning": reasoning})


def _resp(*calls: ToolCall) -> LLMResponse:
    return LLMResponse(tool_calls=list(calls), model="heuristic")


def _name_match(el: UIElement, target: str) -> float:
    t = target.lower().strip().strip('"')
    n = (el.name or "").lower()
    if not t or not n:
        return 0
    if n == t:
        return 1.0
    if t in n:
        return 0.8 - min(len(n) - len(t), 40) / 200
    words = [w for w in re.findall(r"\w+", t) if len(w) > 2]
    if words and all(w in n for w in words):
        return 0.6
    ph = str(el.extra.get("placeholder") or "").lower() + " " + str(el.extra.get("dom_id") or "").lower()
    if t in ph or (words and all(w in ph for w in words)):
        return 0.5
    return 0


def best_match(
    tree: list[UIElement], target: str, roles: set[str] | None = None, editable: bool | None = None
) -> UIElement | None:
    best, score = None, 0.0
    for el in iter_elements(tree):
        if roles and el.role not in roles:
            continue
        if editable is not None and el.editable != editable:
            continue
        if editable is None and not el.actionable:
            continue
        s = _name_match(el, target)
        if s > score:
            best, score = el, s
    return best


class HeuristicLLM:
    name = "heuristic"
    model = "heuristic"
    supports_vision = False

    def __init__(self, seed: int = 7) -> None:
        self.rng = random.Random(seed)
        self.tried: set[tuple[str, str]] = set()
        self.payload_idx: dict[tuple[str, str], int] = {}
        self.empty_submitted: set[str] = set()
        self.screen_attacks: set[tuple[str, str]] = set()
        self.rejected: set[tuple[str, str]] = set()
        self.pending_submit: dict[str, str] = {}  # fingerprint -> element key of the last typed field
        self.typed_this_visit: dict[str, set[str]] = {}
        self.item_plan: dict[str, list[dict[str, Any]]] = {}
        self.item_pos: dict[str, int] = {}
        self.requests = 0

    async def complete(self, req: LLMRequest) -> LLMResponse:
        self.requests += 1
        ctx = req.context
        if req.purpose != "decide" or not ctx:
            return _resp()
        self._note_rejections(ctx)
        if ctx.get("mode") == "scripted":
            return self._scripted(ctx)
        return self._explore(ctx)

    # ------------------------------------------------------------ exploration

    def _note_rejections(self, ctx: dict[str, Any]) -> None:
        recent = ctx.get("recent") or []
        if recent and not recent[-1].get("ok") and recent[-1].get("element"):
            self.rejected.add((recent[-1].get("fingerprint", ""), recent[-1]["element"].get("label", "")))
        if recent and not recent[-1].get("ok") and (recent[-1].get("action") or {}).get("type") == "navigate":
            self.rejected.add(("nav", (recent[-1].get("action") or {}).get("url", "")))

    def _ok(self, fp: str, el: UIElement) -> bool:
        if (fp, el.name) in self.rejected:
            return False
        return not destructive_match(f"{el.label} {el.text}", DEFAULT_DESTRUCTIVE_KEYWORDS) or bool(
            SUBMIT_WORDS.search(el.name) and "place order" in el.name.lower()
        )

    def _explore(self, ctx: dict[str, Any]) -> LLMResponse:
        tree: list[UIElement] = ctx["tree"]
        fp: str = ctx["fingerprint"]
        caps: list[str] = ctx.get("capabilities", [])
        els = [e for e in iter_elements(tree) if e.actionable and self._ok(fp, e)]
        recent = ctx.get("recent") or []
        last_fp = recent[-1].get("fingerprint") if recent else None
        if last_fp != fp:
            self.typed_this_visit[fp] = set()

        login = self._login(ctx, tree, fp)
        if login:
            return login
        # a loading indicator is visible: wait for it once per screen (catches stuck spinners / slow endpoints)
        if (
            any(e.extra.get("busy") for e in iter_elements(tree))
            and (fp, "waited") not in self.screen_attacks
        ):
            self.screen_attacks.add((fp, "waited"))
            return _resp(
                _act({"type": "wait", "until_stable": True}, "Content is still loading; wait for it.")
            )

        inputs = [e for e in els if e.editable]
        buttons = [e for e in els if e.role == "button" and not e.editable]
        # 1) empty-submit attack once per form screen
        if inputs and buttons and fp not in self.empty_submitted:
            submit = self._submit_button(buttons, inputs[0])
            if submit is not None and all(not (e.value or "").strip() for e in inputs):
                self.empty_submitted.add(fp)
                self.tried.add((fp, element_key(submit)))
                return _resp(
                    _act(
                        {"type": "tap", "element_id": submit.id},
                        "Empty-submit attack: submit the form with nothing filled in.",
                    )
                )
        # 2) type attack payloads into untried inputs
        for e in inputs:
            key = (fp, element_key(e))
            if key in self.tried:
                continue
            self.tried.add(key)
            payload = self._payload(fp, e)
            self.pending_submit[fp] = element_key(e)
            self.typed_this_visit.setdefault(fp, set()).add(element_key(e))
            return _resp(
                _act(
                    {"type": "type", "element_id": e.id, "text": payload},
                    f"Attack input '{e.name or e.role}' with {payload[:20]!r}.",
                )
            )
        # 3) submit after typing
        if fp in self.pending_submit and buttons:
            last_key = self.pending_submit.pop(fp)
            field = next((e for e in inputs if element_key(e) == last_key), inputs[-1] if inputs else None)
            submit = self._submit_button(buttons, field)
            if submit is not None:
                self.tried.add((fp, element_key(submit)))
                return _resp(
                    _act(
                        {"type": "tap", "element_id": submit.id},
                        f"Submit with the attack input via '{submit.name}'.",
                    )
                )
        # 4) untried buttons, then links to unvisited pages
        visited = ctx["app_map"].visited_urls if ctx.get("app_map") else set()
        for e in buttons:
            key = (fp, element_key(e))
            if key not in self.tried:
                self.tried.add(key)
                return _resp(_act({"type": "tap", "element_id": e.id}, f"Coverage: try button '{e.name}'."))
        links = [e for e in els if e.role == "link"]
        base = ctx.get("url") or ""
        fresh = []
        for e in links:
            href = str(e.extra.get("href") or "")
            from urllib.parse import urljoin

            full = urljoin(base, href).split("#")[0] if href else ""
            if (fp, element_key(e)) in self.tried:
                continue
            fresh.append((0 if full and full not in visited else 1, e))
        fresh.sort(key=lambda t: t[0])
        if fresh and fresh[0][0] == 0:
            e = fresh[0][1]
            self.tried.add((fp, element_key(e)))
            return _resp(
                _act({"type": "tap", "element_id": e.id}, f"Coverage: open unvisited link '{e.name}'.")
            )
        # 5) screen-level attacks
        if buttons and (fp, "rapid") not in self.screen_attacks:
            self.screen_attacks.add((fp, "rapid"))
            target = next(
                (b for b in buttons if SUBMIT_WORDS.search(b.name) or "add" in b.name.lower()), None
            )
            if target is not None:
                return _resp(
                    _act(
                        {"type": "tap", "element_id": target.id, "repeat": 3},
                        f"Rapid-repeat attack on '{target.name}'.",
                    )
                )
        if inputs and "refresh" in caps and (fp, "refresh") not in self.screen_attacks:
            self.screen_attacks.add((fp, "refresh"))
            return _resp(_act({"type": "refresh"}, "Refresh mid-flow: is state kept?"))
        # 6) unvisited links known from the app map
        if "navigate" in caps and ctx.get("app_map") is not None:
            for url in ctx["app_map"].unvisited_links(ctx.get("allowed_hosts") or None):
                if ("nav", url) in self.rejected:
                    continue
                self.rejected.add(("nav", url))  # never retry the same deep link
                return _resp(_act({"type": "navigate", "url": url}, f"Deep link to an unvisited page: {url}"))
        # 7) remaining links (visited targets), re-typing inputs with the next payload
        if fresh:
            e = fresh[0][1]
            self.tried.add((fp, element_key(e)))
            return _resp(_act({"type": "tap", "element_id": e.id}, f"Coverage: try link '{e.name}'."))
        for e in inputs:
            key = (fp, element_key(e))
            n = self.payload_idx.get(key, 0)
            if n < len(self._payloads(e)) and element_key(e) not in self.typed_this_visit.get(fp, set()):
                payload = self._payload(fp, e)
                self.pending_submit[fp] = element_key(e)
                self.typed_this_visit.setdefault(fp, set()).add(element_key(e))
                return _resp(
                    _act(
                        {"type": "type", "element_id": e.id, "text": payload},
                        f"Next attack payload for '{e.name or e.role}'.",
                    )
                )
        if "back" in caps and recent and (fp, "back") not in self.screen_attacks:
            self.screen_attacks.add((fp, "back"))
            return _resp(_act({"type": "back"}, "Nothing new here: go back."))
        if "navigate" in caps and ctx.get("base_url") and visited:
            options = sorted(visited)
            return _resp(_act({"type": "navigate", "url": self.rng.choice(options)}, "Revisit a known page."))
        return _resp(
            ToolCall(name="finish", input={"summary": "Heuristic explorer covered every reachable element."})
        )

    def _payloads(self, e: UIElement) -> list[str]:
        p = payloads_for(e)
        if not p:
            p = [DEFAULT_TEXT, "A" * 300, "<b>bold</b>"]
        return p

    def _payload(self, fp: str, e: UIElement) -> str:
        key = (fp, element_key(e))
        p = self._payloads(e)
        n = self.payload_idx.get(key, 0)
        self.payload_idx[key] = n + 1
        return p[n % len(p)]

    def _submit_button(self, buttons: list[UIElement], field: UIElement | None) -> UIElement | None:
        if not buttons:
            return None
        if field is not None:
            num = int(field.id[1:]) if field.id[1:].isdigit() else 0
            after = [b for b in buttons if b.id[1:].isdigit() and int(b.id[1:]) > num]
            if after:
                return min(after, key=lambda b: int(b.id[1:]))
        return next((b for b in buttons if SUBMIT_WORDS.search(b.name)), None)

    # ------------------------------------------------------------ login macro

    def _login(self, ctx: dict[str, Any], tree: list[UIElement], fp: str) -> LLMResponse | None:
        accounts = ctx.get("accounts") or []
        els = list(iter_elements(tree))
        pw = next(
            (
                e
                for e in els
                if e.editable and (e.extra.get("input_type") == "password" or "password" in e.name.lower())
            ),
            None,
        )
        if pw is None or not accounts:
            return None
        acct = accounts[0]
        user = next(
            (
                e
                for e in els
                if e.editable
                and e is not pw
                and re.search(r"email|user|login|phone", f"{e.name} {e.extra.get('input_type', '')}", re.I)
            ),
            None,
        )
        # one empty-password attempt first (validation check), then a real login
        if fp not in self.empty_submitted and user is not None and acct.get("username_env"):
            if not (user.value or "").strip():
                return _resp(
                    _act(
                        {
                            "type": "type",
                            "element_id": user.id,
                            "text": f"{{{{env:{acct['username_env']}}}}}",
                        },
                        "Fill the username to test the empty-password validation.",
                    )
                )
            submit = self._submit_button([e for e in els if e.role == "button"], pw)
            if submit is not None:
                self.empty_submitted.add(fp)
                return _resp(
                    _act(
                        {"type": "tap", "element_id": submit.id},
                        "Submit with an empty password (validation check).",
                    )
                )
        if user is not None and acct.get("username_env") and not (user.value or "").strip():
            return _resp(
                _act(
                    {"type": "type", "element_id": user.id, "text": f"{{{{env:{acct['username_env']}}}}}"},
                    "Log in with the test account.",
                )
            )
        if acct.get("password_env") and not (pw.value or "").strip():
            return _resp(
                _act(
                    {
                        "type": "type",
                        "element_id": pw.id,
                        "text": f"{{{{env:{acct['password_env']}}}}}",
                        "submit": True,
                    },
                    "Enter the test password and submit.",
                )
            )
        return None

    # ------------------------------------------------------------ scripted

    def _scripted(self, ctx: dict[str, Any]) -> LLMResponse:
        items: list[dict[str, Any]] = ctx.get("checklist") or []
        cur: int | None = ctx.get("current_item")
        if cur is None:
            return _resp(ToolCall(name="finish", input={"summary": "All checklist items recorded."}))
        item = items[cur - 1]
        tree: list[UIElement] = ctx["tree"]
        if item["kind"] == "expect":
            ok, evidence = self._check_expectation(item["text"], tree, ctx)
            return _resp(
                ToolCall(
                    name="mark_step_result",
                    input={"step_index": cur, "status": "passed" if ok else "failed", "evidence": evidence},
                )
            )
        key = f"{ctx.get('test_case')}:{cur}"
        if key not in self.item_plan:
            self.item_plan[key] = self._plan(item["text"], ctx)
            self.item_pos[key] = 0
        plan = self.item_plan[key]
        pos = self.item_pos[key]
        recent = ctx.get("recent") or []
        if pos > 0 and recent and not recent[-1].get("ok") and recent[-1].get("checklist_item") == cur:
            return _resp(
                ToolCall(
                    name="mark_step_result",
                    input={
                        "step_index": cur,
                        "status": "failed",
                        "evidence": f"Action failed: {recent[-1].get('error')}",
                    },
                )
            )
        if pos >= len(plan):
            title = ctx.get("url") or ""
            return _resp(
                ToolCall(
                    name="mark_step_result",
                    input={"step_index": cur, "status": "passed", "evidence": f"Done; now on {title}"},
                )
            )
        sub = plan[pos]
        self.item_pos[key] = pos + 1
        if sub["op"] == "login":
            self.empty_submitted.add("__scripted__" + key)  # no validation probing in scripted mode
            r = self._login(ctx, tree, "__scripted__" + key)
            if r is not None:
                self.item_pos[key] = pos  # repeat until the login form is gone
                return r
            return self._scripted(ctx)
        if sub["op"] == "navigate":
            return _resp(_act({"type": "navigate", "url": sub["url"]}, f"Step {cur}: open {sub['url']}"))
        if sub["op"] == "type":
            el = best_match(tree, sub["field"], editable=True) or next(
                (e for e in iter_elements(tree) if e.editable), None
            )
            if el is None:
                return _resp(
                    ToolCall(
                        name="mark_step_result",
                        input={
                            "step_index": cur,
                            "status": "failed",
                            "evidence": f"No input field matching '{sub['field']}'",
                        },
                    )
                )
            return _resp(
                _act(
                    {"type": "type", "element_id": el.id, "text": sub["text"]},
                    f"Step {cur}: type into {el.name}",
                )
            )
        if sub["op"] == "tap":
            el = best_match(
                tree,
                sub["target"],
                roles={"button", "link", "checkbox", "radio", "tab", "menuitem", "option"},
            )
            if el is None:
                el = best_match(tree, sub["target"])
            if el is None:
                return _resp(
                    ToolCall(
                        name="mark_step_result",
                        input={
                            "step_index": cur,
                            "status": "failed",
                            "evidence": f"No element matching '{sub['target']}' on the screen",
                        },
                    )
                )
            return _resp(_act({"type": "tap", "element_id": el.id}, f"Step {cur}: tap {el.name}"))
        if sub["op"] == "back":
            return _resp(_act({"type": "back"}, f"Step {cur}: go back"))
        if sub["op"] == "wait":
            return _resp(_act({"type": "wait", "until_stable": True}, f"Step {cur}: wait"))
        return _resp(
            ToolCall(
                name="mark_step_result",
                input={
                    "step_index": cur,
                    "status": "blocked",
                    "evidence": f"Heuristic mode cannot interpret: {item['text']}",
                },
            )
        )

    def _plan(self, text: str, ctx: dict[str, Any]) -> list[dict[str, Any]]:
        plan: list[dict[str, Any]] = []
        parts = re.split(r",?\s+(?:and then|then|and)\s+|;\s*", text.strip().rstrip("."))
        last_field = ""
        for part in parts:
            p = part.strip()
            low = p.lower()
            if not p:
                continue
            m = re.search(
                r"(?:open|go to|navigate to|visit)\s+(?:the\s+)?(?:url\s+)?\"?((?:https?://|/)\S+?)\"?$",
                p,
                re.I,
            )
            if m:
                plan.append({"op": "navigate", "url": m.group(1)})
                continue
            if (
                re.search(r"(?<![/\w])(log ?in|sign ?in)\b(?!\.)", low)
                and "click" not in low
                and "tap" not in low
            ):
                plan.append({"op": "login"})
                continue
            m = re.search(
                r"(?:enter|type|fill in|input)\s+(?:(.+?)\s+)?\"([^\"]*)\"(?:\s+(?:in|into)\s+(?:the\s+)?(.+?))?(?:\s+field|\s+box)?$",
                p,
                re.I,
            )
            if m:
                field = (m.group(3) or m.group(1) or "").strip()
                last_field = field or last_field
                plan.append({"op": "type", "field": field, "text": m.group(2)})
                continue
            m = re.search(r"set\s+(?:the\s+)?(.+?)\s+to\s+\"?(-?[\w.]+)\"?$", p, re.I)
            if m:
                plan.append({"op": "type", "field": m.group(1), "text": m.group(2)})
                continue
            m = re.search(
                r"(?:click|tap|press|choose|select|submit)\s+(?:on\s+)?(?:the\s+)?\"?([^\"]+?)\"?(?:\s+(?:button|link|tab))?$",
                p,
                re.I,
            )
            if m:
                plan.append({"op": "tap", "target": m.group(1)})
                continue
            m = re.search(r"^(?:open|go to)\s+(?:the\s+)?(.+?)(?:\s+page)?$", p, re.I)
            if m:
                plan.append({"op": "tap", "target": m.group(1)})
                continue
            if re.match(r"^(apply|save|submit|continue|checkout)\b", low):
                plan.append({"op": "tap", "target": low.split()[0]})
                continue
            if re.search(r"\b(go )?back\b", low):
                plan.append({"op": "back"})
                continue
            if low.startswith("wait"):
                plan.append({"op": "wait"})
                continue
            plan.append({"op": "unknown", "text": p})
        return plan

    def _check_expectation(self, text: str, tree: list[UIElement], ctx: dict[str, Any]) -> tuple[bool, str]:
        screen_text = " ".join(
            " ".join(filter(None, [e.label, e.text, e.value or ""])) for e in iter_elements(tree)
        )
        quoted = re.findall(r"\"([^\"]+)\"", text)
        if quoted:
            low_screen = screen_text.lower()
            missing = [q for q in quoted if not re.search(r"(?<!\w)" + re.escape(q.lower()), low_screen)]
            negate = bool(re.search(r"\b(no|not|never|without)\b", text.lower()))
            if negate:
                ok = len(missing) == len(quoted)
                return ok, ("None of " if ok else "Found ") + ", ".join(
                    repr(q) for q in quoted
                ) + " on screen"
            if missing:
                return False, f"Not found on screen: {', '.join(repr(m) for m in missing)}"
            return True, f"Found on screen: {', '.join(repr(q) for q in quoted)}"
        m = re.search(r"(?:url|page)\s+(?:contains|is)\s+(\S+)", text, re.I)
        if m:
            url = ctx.get("url") or ctx.get("activity") or ""
            return m.group(1).strip("\"'") in url, f"Current location: {url}"
        words = [
            w
            for w in re.findall(r"[A-Za-z]{4,}", text)
            if w.lower()
            not in {"shown", "displayed", "visible", "should", "message", "there", "with", "that", "page"}
        ]
        hits = [w for w in words if w.lower() in screen_text.lower()]
        ok = bool(words) and len(hits) / len(words) >= 0.6
        return ok, f"Keywords found: {hits} of {words} (heuristic check)"
