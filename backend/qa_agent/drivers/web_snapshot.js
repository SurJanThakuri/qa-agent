// Returns a normalized UI tree for the current document and tags elements with data-qa-id.
// Evaluated by qa_agent.drivers.web.WebDriver.observe(). Must be a single arrow-function expression.
(maxElements) => {
  let counter = 0;
  document.querySelectorAll("[data-qa-id]").forEach((el) => el.removeAttribute("data-qa-id"));

  const TAG_ROLE = {
    A: "link", BUTTON: "button", SELECT: "combobox", TEXTAREA: "textbox", IMG: "image",
    H1: "heading", H2: "heading", H3: "heading", H4: "heading", H5: "heading", H6: "heading",
    NAV: "navigation", HEADER: "banner", FOOTER: "contentinfo", MAIN: "main", FORM: "form",
    TABLE: "table", TR: "row", TD: "cell", TH: "columnheader", UL: "list", OL: "list", LI: "listitem",
    LABEL: "label", DIALOG: "dialog", SUMMARY: "button", OPTION: "option", P: "text", CODE: "text",
  };
  const INPUT_ROLE = {
    checkbox: "checkbox", radio: "radio", submit: "button", button: "button", reset: "button",
    range: "slider", number: "spinbutton", search: "searchbox", image: "button", file: "button",
  };
  const CONTAINER_ROLES = new Set(["navigation", "banner", "contentinfo", "main", "form", "table", "list", "dialog", "row"]);
  const SKIP = new Set(["SCRIPT", "STYLE", "NOSCRIPT", "TEMPLATE", "META", "LINK", "HEAD", "SVG", "PATH", "BR"]);

  const clip = (s, n) => { s = (s || "").replace(/\s+/g, " ").trim(); return s.length > n ? s.slice(0, n - 1) + "…" : s; };

  function visible(el, rect, style) {
    if (style.display === "none" || style.visibility === "hidden" || Number(style.opacity) === 0) return false;
    if (rect.width < 1 || rect.height < 1) return false;
    return true;
  }
  function roleOf(el) {
    const explicit = el.getAttribute("role");
    if (explicit) return explicit.split(" ")[0];
    if (el.tagName === "INPUT") return INPUT_ROLE[(el.type || "text").toLowerCase()] || "textbox";
    if (el.tagName === "A" && !el.hasAttribute("href")) return null;
    return TAG_ROLE[el.tagName] || null;
  }
  function ownText(el) {
    let t = "";
    for (const n of el.childNodes) if (n.nodeType === 3) t += n.textContent;
    return clip(t, 160);
  }
  function labelOf(el, role) {
    const aria = el.getAttribute("aria-label");
    if (aria) return clip(aria, 120);
    const lb = el.getAttribute("aria-labelledby");
    if (lb) {
      const t = lb.split(/\s+/).map((id) => document.getElementById(id)?.innerText || "").join(" ");
      if (t.trim()) return clip(t, 120);
    }
    if (el.labels && el.labels.length) return clip(el.labels[0].innerText, 120);
    if (el.tagName === "IMG") return clip(el.getAttribute("alt") || "", 120);
    if (["button", "link", "heading", "tab", "menuitem", "option", "label", "columnheader"].includes(role))
      return clip(el.innerText || el.value || el.getAttribute("title") || "", 120);
    return clip(el.getAttribute("title") || "", 120);
  }
  function accessibleNameMissing(el, role, label) {
    if (["textbox", "checkbox", "radio", "combobox", "searchbox", "spinbutton", "slider"].includes(role))
      return !label && !(el.getAttribute("title") || "").trim();
    if (["button", "link"].includes(role)) return !label && !el.querySelector("img[alt]:not([alt=''])");
    return false;
  }
  function isClickable(el, role, style) {
    if (["button", "link", "checkbox", "radio", "combobox", "tab", "menuitem", "option", "switch", "summary"].includes(role)) return true;
    if (el.onclick || el.hasAttribute("onclick")) return true;
    if (style.cursor === "pointer" && !el.closest("a,button")) return true;
    return false;
  }

  function walk(el, out) {
    if (counter >= maxElements) return;
    if (SKIP.has(el.tagName.toUpperCase())) return;
    const style = getComputedStyle(el);
    if (style.display === "none" || style.visibility === "hidden") return;
    const rect = el.getBoundingClientRect();
    const role = roleOf(el);
    const text = ownText(el);
    const isVisible = visible(el, rect, style);
    const isSpinner = role === "progressbar" || /spinner|loading|skeleton/i.test(el.className && el.className.baseVal === undefined ? el.className : "");
    const interesting = isVisible && (role || text || isSpinner);
    let node = null;
    if (interesting) {
      const effRole = isSpinner && !role ? "progressbar" : (role || "text");
      const id = "e" + (++counter);
      el.setAttribute("data-qa-id", id);
      const label = labelOf(el, effRole);
      const editable = ["textbox", "searchbox", "spinbutton", "combobox"].includes(effRole) && !el.disabled && !el.readOnly
        || el.isContentEditable;
      const extra = { tag: el.tagName.toLowerCase() };
      if (el.tagName === "A") extra.href = el.getAttribute("href");
      if (el.tagName === "INPUT") extra.input_type = el.type;
      if (el.getAttribute("placeholder")) extra.placeholder = el.getAttribute("placeholder");
      if (el.tagName === "IMG") { extra.src = el.currentSrc || el.src; extra.img_broken = el.complete && el.naturalWidth === 0; }
      if (el.type === "checkbox" || el.type === "radio") extra.checked = el.checked;
      if (isSpinner || el.getAttribute("aria-busy") === "true") extra.busy = true;
      if (el.id) extra.dom_id = el.id;
      if (accessibleNameMissing(el, effRole, label)) extra.missing_label = true;
      if (text && (el.scrollWidth > el.clientWidth + 2) && style.overflowX === "visible" && el.clientWidth > 0) extra.overflow = true;
      const parentCard = el.parentElement && el.parentElement.getBoundingClientRect();
      if (text && parentCard && rect.right > parentCard.right + 4 && style.whiteSpace === "nowrap") extra.overflow = true;
      node = {
        id, role: effRole, label,
        text: effRole === "textbox" ? "" : (text && text !== label ? text : ""),
        value: ("value" in el && el.tagName !== "BUTTON" && el.tagName !== "LI" && el.tagName !== "OPTION")
          ? (el.type === "password" ? (el.value ? "••••" : "") : String(el.value ?? "")) : null,
        bounds: { x: Math.round(rect.x), y: Math.round(rect.y), width: Math.round(rect.width), height: Math.round(rect.height) },
        enabled: !el.disabled && el.getAttribute("aria-disabled") !== "true",
        focused: document.activeElement === el,
        clickable: isClickable(el, effRole, style),
        editable: !!editable,
        children: [],
        extra,
      };
      if (effRole === "text" && !text && !CONTAINER_ROLES.has(effRole)) {
        // structural element without own text: don't emit
        el.removeAttribute("data-qa-id"); counter--; node = null;
      }
    }
    const target = node ? node.children : out;
    // Leaf-ish roles: don't descend for text inside buttons/links/headings to keep the tree compact.
    if (!node || !["button", "link", "heading", "image", "textbox", "label", "option", "combobox"].includes(node.role)) {
      for (const child of el.children) walk(child, target);
    }
    if (node) out.push(node);
  }

  const roots = [];
  if (document.body) walk(document.body, roots);
  return {
    tree: roots,
    title: document.title,
    url: location.href,
    viewport: { width: innerWidth, height: innerHeight },
    truncated: counter >= maxElements,
  };
}
