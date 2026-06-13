// Page-level shared chrome: the page header and the manual refresh control.
import { h, icon } from "./dom.js";
import { ICONS } from "./icons.js";
import { store, refreshAll } from "./store.js";

export function pageHeader(title, subtitle, actions = []) {
  return h("div.topbar",
    h("div", { style: { display: "flex", alignItems: "center", gap: "12px" } },
      h("button.icon-btn.hamburger", {
        "aria-label": "Toggle navigation",
        onClick: () => window.dispatchEvent(new CustomEvent("toggle-nav")),
      }, icon(ICONS.menu)),
      h("div",
        h("h1", title),
        subtitle ? h("p.subtitle", subtitle) : null)),
    h("div.topbar-actions", ...actions.filter(Boolean)));
}

// Manual refresh (FR-7). Disables + spins while in flight, then calls onDone.
export function refreshButton(onDone) {
  const btn = h("button.btn",
    icon(ICONS.refresh),
    h("span", "Refresh"));
  btn.addEventListener("click", async () => {
    if (store.refreshing) return;
    btn.disabled = true;
    btn.querySelector(".i").classList.add("spin");
    try {
      await refreshAll();
      if (onDone) await onDone();
    } finally {
      // onDone usually re-renders the page, replacing this button
      btn.disabled = false;
      const i = btn.querySelector(".i");
      if (i) i.classList.remove("spin");
    }
  });
  return btn;
}
