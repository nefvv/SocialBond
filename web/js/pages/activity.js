// Activity: the platform API call log, rolled-up totals, and live rate-limit
// usage (NFR-4). Makes the tool's behaviour transparent.
import { h, mount, icon } from "../dom.js";
import { api } from "../api.js";
import { get } from "../store.js";
import { ICONS } from "../icons.js";
import { compact, clockTime, relativeTime } from "../format.js";
import {
  pColor, pLabel, platformDot, badge, banner, sectionTitle, skLine, skBlock,
} from "../components.js";
import { pageHeader, refreshButton } from "../ui.js";

export async function render(ctx, main) {
  mount(main, skeleton());
  let data;
  try {
    data = await get("activity", () => api.activity(80), { force: true });
  } catch (e) {
    return mount(main, h("div.page", banner({ kind: "danger", title: "Couldn't load activity", sub: e.message })));
  }

  const s = data.summary;
  const page = h("div.page",
    pageHeader("Activity", "Every platform API call, with quota usage and errors",
      [refreshButton(() => render(ctx, main))]),

    h("div.hero-grid",
      summaryCard(ICONS.activity, "API calls", compact(s.total_calls), "logged"),
      summaryCard(ICONS.alert, "Errors", compact(s.total_errors),
        s.total_errors ? "needs a look" : "all clear", s.total_errors ? "danger" : "success"),
      summaryCard(ICONS.refresh, "Platforms tracked", String(data.rate_limits.length), "with quota limits")),

    sectionTitle("Rate limits"),
    h("div.grid.grid-3", ...data.rate_limits.map(rateCard)),

    s.last_error
      ? banner({ kind: "danger", title: "Most recent error",
          sub: `${pLabel(s.last_error.platform)} · ${s.last_error.endpoint} — ${s.last_error.message}` })
      : null,

    sectionTitle("Call log"),
    logTable(data.events));

  mount(main, page);
}

function summaryCard(ic, label, value, sub, kind) {
  return h("div.card.hero-card",
    h("div.hero-label", icon(ic), label),
    h("div.hero-value.tnum", value),
    h("div.hero-delta" + (kind === "danger" ? " delta-down" : kind === "success" ? " delta-up" : ""),
      { style: !kind ? { color: "var(--text-faint)" } : null }, sub));
}

function rateCard(rl) {
  const usedPct = Math.min(100, Math.round((rl.used / rl.limit) * 100));
  const windowLabel = rl.kind === "per_minute" ? "per minute"
    : rl.kind === "per_hour" ? "per hour" : "units / day";
  return h("div.card.card-pad",
    h("div", { style: { display: "flex", alignItems: "center", gap: "8px", marginBottom: "4px" } },
      platformDot(rl.platform),
      h("span", { style: { fontWeight: "600", fontSize: "var(--fs-sm)" } }, pLabel(rl.platform)),
      h("span", { style: { marginLeft: "auto", color: "var(--text-faint)", fontSize: "var(--fs-xs)" } }, windowLabel)),
    h("div", { style: { fontSize: "var(--fs-sm)", color: "var(--text-muted)" } },
      h("b", { class: "tnum", style: { color: "var(--text)" } }, compact(rl.used)),
      ` / ${compact(rl.limit)} used`),
    h("div.ratebar", h("span", { style: { width: usedPct + "%", background: usedPct > 80 ? "var(--danger)" : pColor(rl.platform) } })),
    rl.reset_in_seconds
      ? h("div", { style: { fontSize: "var(--fs-2xs)", color: "var(--text-faint)", marginTop: "6px" } },
          `Window resets in ${rl.reset_in_seconds}s`)
      : h("div", { style: { fontSize: "var(--fs-2xs)", color: "var(--text-faint)", marginTop: "6px" } }, "Full quota available"));
}

function logTable(events) {
  if (!events.length) {
    return h("div.card.card-pad", h("p", { style: { color: "var(--text-muted)", margin: "0", textAlign: "center" } },
      "No API calls logged yet. Hit Refresh to see calls appear here."));
  }
  return h("div.card",
    h("div.log-table",
      h("div.log-row.head",
        h("div", "Time"), h("div", "Platform"), h("div", "Endpoint"),
        h("div", { style: { textAlign: "right" } }, "Units"),
        h("div", { style: { textAlign: "right" } }, "Status")),
      ...events.map(logRow)));
}

function logRow(e) {
  const ok = e.ok === 1 || e.ok === true;
  return h("div.log-row",
    h("div.log-time", { title: e.ts }, clockTime(e.ts)),
    h("div", h("span.platform-tag", platformDot(e.platform), pLabel(e.platform))),
    h("div.log-endpoint", e.method + " " + e.endpoint),
    h("div.log-status.tnum", { style: { textAlign: "right", color: "var(--text-muted)" } }, e.units_cost || 0),
    h("div", { style: { textAlign: "right" } },
      ok ? badge(String(e.status || 200), "success") : badge(String(e.status || "ERR"), "danger")));
}

function skeleton() {
  return h("div.page",
    h("div.topbar", h("div", skLine("120px"), skLine("280px"))),
    h("div.hero-grid", ...[0, 1, 2].map(() => h("div.card.hero-card", skLine("80px"), skBlock(44)))),
    h("div.section-title", skLine("90px")),
    h("div.card.card-pad", skBlock(220)));
}
