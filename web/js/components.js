// Shared UI atoms: platform helpers, badges, banners, honest metric values, and
// the lightweight tooltip/popover layer.
import { h, icon } from "./dom.js";
import { ICONS, PLATFORM_ICONS } from "./icons.js";
import { compact, DASH, isAvailable } from "./format.js";

// Brand colours used ONLY as small accents (UI-3). `color` = vivid (dots, bars,
// markers); `mark` = darker variant that carries a white check legibly (UI-12).
export const PLATFORM = {
  tiktok: { label: "TikTok", color: "#22d3ee", mark: "#0e9bb5" },
  instagram: { label: "Instagram", color: "#ec4899", mark: "#db2777" },
  youtube: { label: "YouTube", color: "#fb4b4b", mark: "#e11d2b" },
};
export const PLATFORM_ORDER = ["tiktok", "instagram", "youtube"];

export function pIcon(platform, cls) {
  return icon(PLATFORM_ICONS[platform] || "", cls);
}
export function pColor(platform) {
  return (PLATFORM[platform] || {}).color || "var(--accent)";
}
export function pLabel(platform) {
  return (PLATFORM[platform] || {}).label || platform;
}

export function platformDot(platform) {
  return h("span.platform-dot", { style: { background: pColor(platform) } });
}

export function platformTag(platform) {
  return h("span.platform-tag", platformDot(platform), pLabel(platform));
}

export function badge(text, kind, opts = {}) {
  const cls = "span.badge" + (kind ? ".badge-" + kind : "");
  const kids = [];
  if (opts.dotColor) kids.push(h("span.dot", { style: { background: opts.dotColor } }));
  kids.push(text);
  return h(cls, ...kids);
}

const STATUS_MAP = {
  connected: ["Connected", "success"],
  expired: ["Re-auth required", "warning"],
  disconnected: ["Not connected", null],
};
export function statusBadge(status) {
  const [label, kind] = STATUS_MAP[status] || ["Unknown", null];
  return badge(label, kind);
}

export function banner({ kind, title, sub, action }) {
  const ic = kind === "danger" ? ICONS.alert : kind === "warning" ? ICONS.alert : ICONS.info;
  return h(
    "div.banner" + (kind ? ".banner-" + kind : ""),
    h("span.icon", { html: ic }),
    h("div.banner-body", h("div.banner-title", title), sub ? h("div.banner-sub", sub) : null),
    action || null
  );
}

export function sectionTitle(text, right) {
  if (right) {
    return h(
      "div",
      { style: { display: "flex", alignItems: "center", justifyContent: "space-between", margin: "30px 0 12px" } },
      h("div.section-title", { style: { margin: "0" } }, text),
      right
    );
  }
  return h("div.section-title", text);
}

// Honest metric value: real number compact-formatted, or an em-dash with a
// tooltip explaining *why* it's unavailable — never a misleading zero (UI-17).
export function metricValue(n, dashReason) {
  if (isAvailable(n)) return h("span.tnum", compact(n));
  return h("span.muted-dash", { "data-tip": dashReason || "Not available for this account" }, DASH);
}

export function avatar(name, color) {
  const initial = (name || "?").trim().charAt(0).toUpperCase();
  return h("div.acct-avatar", { style: { background: color || "var(--accent)" } }, initial);
}

// ---- tooltip + popover layer ---------------------------------------------
let tipEl = null;
let popEl = null;

export function initTooltips() {
  document.addEventListener("mouseover", (e) => {
    const t = e.target.closest("[data-tip]");
    if (!t) return;
    showTip(t, t.getAttribute("data-tip"));
  });
  document.addEventListener("mouseout", (e) => {
    if (e.target.closest("[data-tip]")) hideTip();
  });
  document.addEventListener("focusin", (e) => {
    const t = e.target.closest("[data-tip]");
    if (t) showTip(t, t.getAttribute("data-tip"));
  });
  document.addEventListener("focusout", hideTip);
  window.addEventListener("scroll", hideTip, true);
}

function showTip(target, text) {
  hideTip();
  tipEl = h("div.tip-pop", text);
  document.body.appendChild(tipEl);
  const r = target.getBoundingClientRect();
  const tr = tipEl.getBoundingClientRect();
  let left = r.left + r.width / 2 - tr.width / 2;
  left = Math.max(8, Math.min(left, window.innerWidth - tr.width - 8));
  let top = r.top - tr.height - 8;
  if (top < 8) top = r.bottom + 8;
  tipEl.style.left = left + "px";
  tipEl.style.top = top + "px";
}
function hideTip() {
  if (tipEl) {
    tipEl.remove();
    tipEl = null;
  }
}

export function showPopover(target, node) {
  hidePopover();
  popEl = node;
  document.body.appendChild(popEl);
  const r = target.getBoundingClientRect();
  const pr = popEl.getBoundingClientRect();
  let left = r.left + r.width / 2 - pr.width / 2;
  left = Math.max(10, Math.min(left, window.innerWidth - pr.width - 10));
  let top = r.bottom + 9;
  if (top + pr.height > window.innerHeight - 10) top = r.top - pr.height - 9;
  popEl.style.left = left + "px";
  popEl.style.top = top + "px";
}
export function hidePopover() {
  if (popEl) {
    popEl.remove();
    popEl = null;
  }
}

// ---- skeleton helpers -----------------------------------------------------
export function skLine(width) {
  return h("div.skeleton.sk-line", { style: { width: width || "100%" } });
}
export function skBlock(height) {
  return h("div.skeleton", { style: { height: (height || 100) + "px", width: "100%" } });
}
