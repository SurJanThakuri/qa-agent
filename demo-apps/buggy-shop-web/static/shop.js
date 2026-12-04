// Shared helpers + layout for Buggy Shop. See PLANTED_BUGS.md.
const Shop = {
  cart() { try { return JSON.parse(localStorage.getItem("cart") || "[]"); } catch { return []; } },
  saveCart(c) { localStorage.setItem("cart", JSON.stringify(c)); Shop.renderCount(); },
  user() { try { return JSON.parse(localStorage.getItem("user") || "null"); } catch { return null; } },
  money(n) { return (n < 0 ? "-$" : "$") + Math.abs(n).toFixed(2); },
  renderCount() {
    const el = document.getElementById("cart-count");
    if (el) el.textContent = Shop.cart().reduce((s, i) => s + i.qty, 0);
  },
  layout() {
    const header = document.createElement("header");
    header.innerHTML = `
      <span class="brand">Buggy Shop</span>
      <a href="/products.html">Products</a>
      <a href="/cart.html">Cart (<span id="cart-count">0</span>)</a>
      <a href="/profile.html">Profile</a>
      <a href="/help.html">Help</a>`;
    document.body.prepend(header);
    const footer = document.createElement("footer");
    // BUG-15: Terms link points to a page that does not exist (404)
    footer.innerHTML = `© 2026 Buggy Shop · <a href="/terms.html">Terms</a> · <a href="/help.html">Help</a>`;
    document.body.append(footer);
    Shop.renderCount();
  },
  requireLogin() {
    if (!Shop.user()) location.href = "/login.html";
  },
};
