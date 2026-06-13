// App shell: sidebar, routing, theme + collapse controls, and boot.
import { h, mount, icon } from "./dom.js";
import { ICONS } from "./icons.js";
import { loadHealth, store, get, toast } from "./store.js";
import { api } from "./api.js";
import { onRoute, navigate } from "./router.js";
import { initTooltips, hidePopover } from "./components.js";
import { currentTheme, toggleTheme } from "./theme.js";

import * as overview from "./pages/overview.js";
import * as videos from "./pages/videos.js";
import * as connections from "./pages/connections.js";
import * as activity from "./pages/activity.js";

const PAGES = {
  overview: overview.render,
  videos: videos.render,
  connections: connections.render,
  activity: activity.render,
};

const NAV = [
  { section: "Dashboard" },
  { path: "overview", label: "Overview", icon: ICONS.overview },
  { path: "videos", label: "Videos", icon: ICONS.videos },
  { section: "Account" },
  { path: "connections", label: "Connections", icon: ICONS.connections, badge: "reconcile" },
  { path: "activity", label: "Activity", icon: ICONS.activity },
];

const navItems = {};
let badgeEl = null;

function buildSidebar() {
  const sidebar = document.getElementById("sidebar");
  const nav = h("nav.nav");
  for (const item of NAV) {
    if (item.section) {
      nav.appendChild(h("div.nav-section-label", item.section));
      continue;
    }
    const el = h("button.nav-item", {
      onClick: () => { navigate(item.path); closeMobileNav(); },
    }, icon(item.icon), h("span", item.label));
    if (item.badge === "reconcile") {
      badgeEl = h("span.badge-count", { hidden: true }, "0");
      el.appendChild(badgeEl);
    }
    navItems[item.path] = el;
    nav.appendChild(el);
  }

  mount(sidebar,
    h("div.brand",
      h("div.logo", icon(ICONS.connections)),
      h("span.brand-name", "SocialBond")),
    nav,
    h("div.nav-spacer"),
    h("div.sidebar-foot",
      themeToggleItem(),
      h("button.nav-item", { onClick: toggleCollapse, "aria-label": "Collapse sidebar" },
        icon(ICONS.sidebar), h("span", "Collapse"))));
}

function themeToggleItem() {
  const render = () => (currentTheme() === "dark"
    ? [icon(ICONS.sun), h("span", "Light mode")]
    : [icon(ICONS.moon), h("span", "Dark mode")]);
  const btn = h("button.nav-item", { onClick: toggleTheme, "aria-label": "Toggle theme" }, ...render());
  window.addEventListener("themechange", () => mount(btn, ...render()));
  return btn;
}

function toggleCollapse() {
  const app = document.getElementById("app");
  app.classList.toggle("collapsed");
  try { localStorage.setItem("sb-collapsed", app.classList.contains("collapsed") ? "1" : "0"); } catch (e) {}
}

// ---- mobile nav -----------------------------------------------------------
function openMobileNav() {
  document.getElementById("app").classList.add("nav-open");
  const scrim = document.getElementById("scrim");
  scrim.hidden = false;
  scrim.onclick = closeMobileNav;
}
function closeMobileNav() {
  document.getElementById("app").classList.remove("nav-open");
  document.getElementById("scrim").hidden = true;
}
window.addEventListener("toggle-nav", () => {
  document.getElementById("app").classList.contains("nav-open") ? closeMobileNav() : openMobileNav();
});

// ---- routing --------------------------------------------------------------
async function dispatch(route) {
  const main = document.getElementById("main");
  const path = PAGES[route.path] ? route.path : "overview";

  // tear down any transient layers from the previous page
  hidePopover();
  videos.closeDrawer();

  for (const [p, el] of Object.entries(navItems)) el.classList.toggle("active", p === path);
  closeMobileNav();
  main.scrollTo ? window.scrollTo(0, 0) : null;

  try {
    await PAGES[path](route, main);
  } catch (e) {
    mount(main, h("div.page",
      h("div.banner.banner-danger",
        h("span.icon", { html: ICONS.alert }),
        h("div.banner-body",
          h("div.banner-title", "Something went wrong"),
          h("div.banner-sub", e.message || String(e))))));
    console.error(e);
  }
  refreshBadges();
}

async function refreshBadges() {
  if (!badgeEl) return;
  try {
    const recon = store.cache.reconcile || (await get("reconcile", api.reconcile));
    const n = recon.pending_count || 0;
    badgeEl.textContent = String(n);
    badgeEl.hidden = n === 0;
  } catch (e) {
    badgeEl.hidden = true;
  }
}

// ---- boot -----------------------------------------------------------------
window.addEventListener("unhandledrejection", (e) => {
  console.error(e.reason);
  toast("Error: " + ((e.reason && e.reason.message) || e.reason), "error", 9000);
});
window.addEventListener("error", (e) => {
  toast("Error: " + e.message, "error", 9000);
});

async function boot() {
  try {
    if (localStorage.getItem("sb-collapsed") === "1")
      document.getElementById("app").classList.add("collapsed");
  } catch (e) {}

  initTooltips();
  buildSidebar();

  try {
    await loadHealth();
  } catch (e) {
    toast("Can't reach the server", "error");
  }

  onRoute(dispatch);
  refreshBadges();
}

boot();
