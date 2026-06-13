// Overview: combined hero stats with per-platform breakdown, per-account cards,
// and quick highlights (UI-8). Honest about partial data (UI-21).
import { h, mount, icon } from "../dom.js";
import { api } from "../api.js";
import { store, get, refreshAll, toast } from "../store.js";
import { navigate } from "../router.js";
import { ICONS } from "../icons.js";
import { compact, full, relativeTime, trendDelta, pct, duration } from "../format.js";
import {
  PLATFORM_ORDER, pColor, pLabel, platformDot, badge, banner, statusBadge,
  avatar, metricValue, sectionTitle, skLine, skBlock,
} from "../components.js";
import { sparkline } from "../sparkline.js";
import { pageHeader, refreshButton } from "../ui.js";

export async function render(ctx, main) {
  mount(main, skeleton());
  let analytics, videos, recon;
  try {
    analytics = await get("analytics", api.analytics);
    videos = await get("videos:date:all", () => api.videos("date", "all"));
    recon = await get("reconcile", api.reconcile);
  } catch (e) {
    return mount(main, errorState(e, () => render(ctx, main)));
  }

  const connected = analytics.accounts.filter((a) => a.connected);
  if (connected.length === 0) {
    return mount(main, emptyState());
  }

  const header = pageHeader(
    "Overview",
    `Combined performance across ${analytics.included_platforms.length} of 3 platforms`,
    [lastRefreshed(analytics), refreshButton(() => render(ctx, main))]
  );

  const page = h("div.page", header);

  if (analytics.excluded_platforms.length) page.appendChild(partialBanner(analytics));

  page.appendChild(heroGrid(analytics));

  page.appendChild(sectionTitle("Accounts"));
  page.appendChild(
    h("div.grid.grid-3", ...analytics.accounts.map(accountCard))
  );

  page.appendChild(
    h("div.grid.grid-2", { style: { marginTop: "30px" } },
      highlightsCard(videos, recon),
      recentCard(videos))
  );

  mount(main, page);
}

function lastRefreshed(analytics) {
  return h("div.meta-line",
    icon(ICONS.refresh),
    "Updated " + relativeTime(analytics.last_refreshed_at),
    analytics.is_stale ? badge("Cache stale", "warning") : null
  );
}

function partialBanner(analytics) {
  const names = analytics.excluded_platforms
    .map((e) => `${e.label} (${e.status === "expired" ? "re-auth required" : "not connected"})`)
    .join(", ");
  return banner({
    kind: "warning",
    title: `Totals include ${analytics.included_platforms.length} of 3 platforms`,
    sub: `Not included: ${names}.`,
    action: h("button.btn.btn-sm", { onClick: () => navigate("connections") }, "Fix"),
  });
}

function heroGrid(analytics) {
  const n = analytics.included_platforms.length;
  return h("div.hero-grid",
    heroCard("Followers", ICONS.users, analytics.combined.followers, n),
    heroCard("Views", ICONS.eye, analytics.combined.views, n),
    heroCard("Likes", ICONS.heart, analytics.combined.likes, n));
}

function heroCard(label, ic, metric, nPlatforms) {
  const delta = trendDelta(metric.series);
  const total = metric.breakdown.reduce((s, b) => s + b.value, 0);
  return h("div.card.hero-card",
    h("div.hero-label", icon(ic), label,
      h("span", { style: { marginLeft: "auto" } },
        badge(`${nPlatforms} platform${nPlatforms === 1 ? "" : "s"}`, "accent"))),
    h("div.hero-value.tnum", { title: full(metric.total) }, compact(metric.total)),
    delta != null
      ? h("div.hero-delta" + (delta >= 0 ? " delta-up" : " delta-down"),
          (delta >= 0 ? "▲ " : "▼ ") + Math.abs(delta).toFixed(1) + "% · 14 days")
      : h("div.hero-delta", { style: { color: "var(--text-faint)" } }, "—"),
    h("div.hero-spark", sparkline(metric.series, { color: "var(--accent)", height: 38 })),
    h("div.breakdown",
      ...metric.breakdown.map((b) =>
        h("div.breakdown-row",
          platformDot(b.platform),
          h("span", { style: { minWidth: "74px" } }, pLabel(b.platform)),
          h("div.breakdown-bar",
            h("span", { style: { width: pct(b.value, total) + "%", background: pColor(b.platform) } })),
          h("span.pct.tnum", compact(b.value)))))
  );
}

function accountCard(a) {
  const dim = !a.connected;
  return h("div.card.stat-card", { style: dim ? { opacity: "0.72" } : null },
    h("div.acct-head",
      avatar(a.label, pColor(a.platform)),
      h("div", { style: { flex: "1", minWidth: "0" } },
        h("div.acct-name", a.label),
        h("div.acct-handle", a.handle || pLabel(a.platform))),
      statusBadge(a.status)),
    a.connected
      ? h("div",
          statRow("Followers", a.followers),
          statRow("Total views", a.total_views, "This platform doesn't expose lifetime views"),
          statRow("Total likes", a.total_likes, "This platform doesn't expose total likes"),
          statRow("Videos", a.video_count))
      : h("div", { style: { paddingTop: "4px" } },
          h("p", { style: { color: "var(--text-muted)", fontSize: "var(--fs-sm)", margin: "0 0 12px" } },
            a.status === "expired"
              ? "Token expired — re-authorize to include this account."
              : "Connect this account to include it in your totals."),
          h("button.btn.btn-sm.btn-primary",
            { onClick: () => navigate("connections") },
            a.status === "expired" ? "Re-authorize" : "Connect"))
  );
}

function statRow(label, value, dashReason) {
  return h("div.stat-row",
    h("span.label", label),
    h("span.value", metricValue(value, dashReason)));
}

function highlightsCard(videos, recon) {
  const missing = videos.works.filter((w) => w.missing_count > 0).length;
  const pending = recon.pending_count || 0;
  return h("div.card",
    h("div.card-head", h("h2", "Highlights")),
    h("div.card-pad", { style: { display: "flex", flexDirection: "column", gap: "12px" } },
      highlightRow(ICONS.videos, `${videos.count} canonical videos tracked`,
        "Across all connected platforms", null),
      highlightRow(ICONS.alert,
        `${missing} video${missing === 1 ? "" : "s"} missing from a platform`,
        "Not yet cross-posted everywhere",
        missing ? h("button.btn.btn-sm", { onClick: () => navigate("videos", { filter: "missing" }) }, "Review") : null),
      pending
        ? highlightRow(ICONS.sparkle, `${pending} back-fill match${pending === 1 ? "" : "es"} to confirm`,
            "Pre-existing videos detected across platforms",
            h("button.btn.btn-sm", { onClick: () => navigate("connections") }, "Reconcile"))
        : highlightRow(ICONS.check, "Back-fill complete", "No pending matches", null))
  );
}

function highlightRow(ic, title, sub, action) {
  return h("div", { style: { display: "flex", alignItems: "center", gap: "12px" } },
    h("span.icon", { html: ic, style: { color: "var(--text-muted)", display: "grid", placeItems: "center", width: "20px" } }),
    h("div", { style: { flex: "1", minWidth: "0" } },
      h("div", { style: { fontSize: "var(--fs-sm)", fontWeight: "550" } }, title),
      h("div", { style: { fontSize: "var(--fs-xs)", color: "var(--text-faint)" } }, sub)),
    action);
}

function recentCard(videos) {
  const recent = [...videos.works]
    .sort((a, b) => (b.created_at || "").localeCompare(a.created_at || ""))
    .slice(0, 5);
  return h("div.card",
    h("div.card-head", h("h2", "Recent uploads"),
      h("button.btn.btn-sm.btn-ghost", { onClick: () => navigate("videos") }, "All videos")),
    h("div", ...recent.map((w) =>
      h("div", {
        style: { display: "flex", alignItems: "center", gap: "12px", padding: "12px 20px", borderTop: "1px solid var(--border)", cursor: "pointer" },
        onClick: () => navigate("videos", { v: w.id }),
      },
        h("div.thumb", { style: { width: "40px", height: "40px", background: w.accent || "var(--accent)" } },
          icon(ICONS.play)),
        h("div", { style: { flex: "1", minWidth: "0" } },
          h("div.video-title", w.title),
          h("div.video-sub", relativeTime(w.created_at) + " · " + duration(w.duration_seconds))),
        h("div", { style: { display: "flex", gap: "4px" } },
          ...PLATFORM_ORDER.map((p) =>
            w.present_platforms.includes(p)
              ? h("span.platform-dot", { style: { background: pColor(p) }, title: pLabel(p) + " — present" })
              : h("span.platform-dot", { style: { background: "transparent", border: "1.5px dashed var(--border-strong)" }, title: pLabel(p) + " — missing" }))),
        h("div.tnum", { style: { fontWeight: "600", minWidth: "52px", textAlign: "right" } },
          compact(w.combined.views)))))
  );
}

// ---- states ---------------------------------------------------------------
function skeleton() {
  return h("div.page",
    h("div.topbar", h("div", skLine("160px"), skLine("240px"))),
    h("div.hero-grid",
      ...[0, 1, 2].map(() => h("div.card.hero-card", skLine("90px"), skBlock(46), skBlock(38)))),
    h("div.section-title", skLine("90px")),
    h("div.grid.grid-3", ...[0, 1, 2].map(() => h("div.card.card-pad", skBlock(150)))));
}

function emptyState() {
  return h("div.page",
    h("div.empty",
      h("div.empty-art", icon(ICONS.plug)),
      h("h2", "Connect your first account"),
      h("p", "SocialBond brings your TikTok, Instagram, and YouTube videos into one dashboard — combined stats and a present/missing matrix. Connect an account to begin."),
      h("button.btn.btn-primary", { onClick: () => navigate("connections") },
        icon(ICONS.link), "Connect a platform")));
}

function errorState(e, retry) {
  return h("div.page",
    banner({ kind: "danger", title: "Couldn't load analytics", sub: e.message }),
    h("button.btn", { onClick: retry }, "Retry"));
}
