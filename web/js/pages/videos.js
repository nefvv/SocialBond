// Videos: the present/missing matrix (UI-11..14) plus a per-video detail drawer.
// Presence comes straight from the canonical record (FR-10/11); missing metrics
// render as "—" with an explanation, never a zero (FR-9 / UI-17).
import { h, mount, icon } from "../dom.js";
import { api } from "../api.js";
import { get } from "../store.js";
import { navigate } from "../router.js";
import { ICONS } from "../icons.js";
import { compact, full, duration, shortDate, relativeTime, DASH } from "../format.js";
import {
  PLATFORM, PLATFORM_ORDER, pColor, pLabel, platformDot, metricValue, badge,
  banner, showPopover, hidePopover, skLine, skBlock,
} from "../components.js";
import { sparkline } from "../sparkline.js";
import { pageHeader, refreshButton } from "../ui.js";

const FILTERS = [
  ["all", "All"],
  ["missing", "Missing ≥1"],
  ["complete", "On all 3"],
];
// show only works that ARE posted on this platform
const PLATFORM_FILTERS = [
  ["", "Any platform"],
  ["tiktok", "TikTok"],
  ["instagram", "Instagram"],
  ["youtube", "YouTube"],
];
// short-form (TikTok / Reel / Short, ≤90s) vs longer videos
const FORMATS = [
  ["all", "Any length"],
  ["long", "Videos"],
  ["short", "Shorts"],
];
const SORTS = [
  ["date", "Recent"],
  ["views", "Top views"],
  ["title", "A–Z"],
];

export async function render(ctx, main) {
  const sort = ctx.query.sort || "date";
  const filter = ctx.query.filter || "all";
  const platform = ctx.query.platform || "";
  const format = ctx.query.format || "all";

  mount(main, skeleton());
  let data;
  try {
    data = await get(`videos:${sort}:${filter}:${platform}:${format}`,
      () => api.videos(sort, filter, platform, format));
  } catch (e) {
    return mount(main, h("div.page", banner({ kind: "danger", title: "Couldn't load videos", sub: e.message })));
  }

  const page = h("div.page",
    pageHeader("Videos", "Which videos exist on which platform — and which are missing",
      [refreshButton(() => render(ctx, main))]),
    toolbar({ sort, filter, platform, format }, data.count),
    matrix(data));

  mount(main, page);

  if (ctx.query.v) openDrawer(ctx.query.v, sort, filter);
  else closeDrawer();
}

function toolbar(q, count) {
  const go = (patch) => navigate("videos", { ...q, ...patch });
  return h("div.matrix-toolbar",
    seg(FILTERS, q.filter, (val) => go({ filter: val })),
    seg(PLATFORM_FILTERS, q.platform, (val) => go({ platform: val }),
      "Show only videos that are posted on this platform"),
    seg(FORMATS, q.format, (val) => go({ format: val }),
      "Shorts = short-form content (TikToks, Reels, YouTube Shorts — 90s or less)"),
    h("div.toolbar-spacer"),
    h("span.result-count", `${count} video${count === 1 ? "" : "s"}`),
    seg(SORTS, q.sort, (val) => go({ sort: val })));
}

function seg(options, active, onPick, title) {
  return h("div.seg", title ? { title } : {},
    ...options.map(([val, label]) =>
      h("button" + (val === active ? ".active" : ""), { onClick: () => onPick(val) }, label)));
}

function matrix(data) {
  if (!data.works.length) {
    return h("div.card.card-pad",
      h("div.empty", { style: { margin: "4vh auto" } },
        h("div.empty-art", icon(ICONS.check)),
        h("h2", "Nothing to show"),
        h("p", "No videos match this filter. Every tracked video is fully cross-posted — nice.")));
  }
  return h("div.card",
    h("div.matrix",
      h("div.matrix-head",
        h("div.col.first", "Video"),
        ...PLATFORM_ORDER.map((p) =>
          h("div.col", h("span.platform-tag", platformDot(p), pLabel(p)))),
        h("div.col.last", "Total views")),
      ...data.works.map(row)));
}

function row(work) {
  const open = () => navigate("videos", currentQueryWith({ v: work.id }));
  const rowEl = h("div.matrix-row",
    h("div.cell-video", { onClick: open, tabindex: "0", role: "button",
      onKeydown: (e) => { if (e.key === "Enter") open(); } },
      h("div.thumb", { style: { background: work.accent || "var(--accent)" } },
        icon(ICONS.play),
        h("span.dur", duration(work.duration_seconds))),
      h("div.video-meta",
        h("div.video-title", work.title),
        h("div.video-sub", `${work.present_platforms.length}/3 platforms · ${relativeTime(work.created_at)}`))),
    ...PLATFORM_ORDER.map((p) => platformCell(work, p)),
    cardPlatforms(work),
    h("div.cell-total",
      work.combined.views == null
        ? h("span.muted", DASH)
        : h("span.tnum", { title: full(work.combined.views) }, compact(work.combined.views))));
  return rowEl;
}

function platformCell(work, platform) {
  const cell = work.cells[platform];
  if (cell.present) {
    const disc = h("button.cellmark.present", {
      style: { "--mk": PLATFORM[platform].mark },
      "aria-label": `${pLabel(platform)}: posted — open the live post`,
      onClick: (e) => { e.stopPropagation(); window.open(cell.url, "_blank", "noopener"); },
      onMouseenter: (e) => showCellPop(e.currentTarget, work, platform, cell),
      onMouseleave: hidePopover,
      html: ICONS.checkSmall,
    });
    return h("div.cell-platform", disc);
  }
  return h("div.cell-platform",
    h("span.cellmark.missing", {
      tabindex: "0",
      "data-tip": `Not posted to ${pLabel(platform)}`,
      "aria-label": `${pLabel(platform)}: missing`,
    }));
}

// horizontal platform chips shown only when the grid collapses to cards (UI-22)
function cardPlatforms(work) {
  return h("div.matrix-card-platforms",
    ...PLATFORM_ORDER.map((p) => {
      const cell = work.cells[p];
      if (cell.present) {
        return h("a.chip", { href: cell.url, target: "_blank", rel: "noopener",
          onClick: (e) => e.stopPropagation(), style: { color: "var(--text)" } },
          platformDot(p), pLabel(p), h("span.tnum", { style: { color: "var(--text-faint)" } },
            cell.metrics.views == null ? "" : compact(cell.metrics.views)));
      }
      return h("span.chip.missing", platformDot(p), pLabel(p), h("span", "missing"));
    }));
}

function showCellPop(target, work, platform, cell) {
  const m = cell.metrics || {};
  const reason = `${pLabel(platform)} doesn't expose this metric`;
  const pop = h("div.cell-pop",
    h("div.pop-head", platformDot(platform), pLabel(platform),
      icon(ICONS.external, "")),
    popRow("Views", m.views, reason),
    popRow("Likes", m.likes, reason),
    popRow("Shares", m.shares, reason),
    popRow("Comments", m.comments, reason),
    h("div", { style: { marginTop: "8px", color: "var(--text-faint)", fontSize: "var(--fs-2xs)" } },
      "Click to open · fetched " + relativeTime(cell.fetched_at)));
  showPopover(target, pop);
}
function popRow(label, value, reason) {
  return h("div.pop-row", h("span.label", label), h("span.value", metricValue(value, reason)));
}

// ---- detail drawer --------------------------------------------------------
let drawerEls = null;
let escHandler = null;

async function openDrawer(workId, sort, filter) {
  let detail;
  try {
    detail = await api.video(workId);
  } catch (e) {
    return;
  }
  closeDrawer();
  const close = () => { closeDrawer(); navigate("videos", { sort, filter }); };

  const scrim = h("div.scrim", { onClick: close });
  const missing = detail.missing_platforms;
  const drawer = h("div.drawer", { role: "dialog", "aria-label": detail.title },
    h("div.drawer-head",
      h("div.thumb", { style: { width: "54px", height: "54px", background: detail.accent || "var(--accent)" } },
        icon(ICONS.play)),
      h("div", { style: { flex: "1", minWidth: "0" } },
        h("h2", { style: { margin: "0 0 4px", fontSize: "var(--fs-lg)", letterSpacing: "-0.01em" } }, detail.title),
        h("div.meta-line", duration(detail.duration_seconds),
          h("span.dot-sep"), shortDate(detail.created_at))),
      h("button.icon-btn", { onClick: close, "aria-label": "Close" }, icon(ICONS.x))),
    h("div.drawer-body",
      h("div", { style: { display: "flex", gap: "7px", flexWrap: "wrap", marginBottom: "18px" } },
        ...detail.present_platforms.map((p) => badge(pLabel(p), "success", { dotColor: pColor(p) })),
        ...missing.map((p) => badge("Missing · " + pLabel(p), null, { dotColor: "var(--text-faint)" }))),

      // combined totals
      h("div.card.card-pad", { style: { marginBottom: "16px" } },
        h("div.section-title", { style: { margin: "0 0 10px" } }, "Combined across platforms"),
        h("div.detail-metrics",
          dMetric("Views", detail.combined.views, detail.combined.views_partial),
          dMetric("Likes", detail.combined.likes, detail.combined.likes_partial),
          dMetric("Shares", detail.combined.shares, detail.combined.shares_partial),
          dMetric("Comments", detail.combined.comments, detail.combined.comments_partial)),
        detail.combined_trend && detail.combined_trend.length > 1
          ? h("div", { style: { marginTop: "14px", height: "44px" } },
              sparkline(detail.combined_trend, { color: "var(--accent)", height: 44 }))
          : null),

      h("div.section-title", "Per platform"),
      ...PLATFORM_ORDER.map((p) => detailPlatform(detail, p))));

  document.body.append(scrim, drawer);
  drawerEls = [scrim, drawer];
  escHandler = (e) => { if (e.key === "Escape") close(); };
  document.addEventListener("keydown", escHandler);
  drawer.querySelector(".icon-btn").focus();
}

function dMetric(label, value, partial) {
  return h("div.detail-metric",
    h("div.dm-val", metricValue(value, "Not exposed by every platform this video is on")),
    h("div.dm-label", label, partial ? " *" : ""));
}

function detailPlatform(detail, platform) {
  const cell = detail.cells[platform];
  if (!cell.present) {
    return h("div.detail-platform", { style: { opacity: "0.6" } },
      platformDot(platform),
      h("div", { style: { flex: "1" } },
        h("div", { style: { fontWeight: "550", fontSize: "var(--fs-sm)" } }, pLabel(platform)),
        h("div", { style: { fontSize: "var(--fs-xs)", color: "var(--text-faint)" } }, "Not posted here")),
      badge("Missing"));
  }
  const m = cell.metrics;
  const reason = `${pLabel(platform)} doesn't expose this metric`;
  const trend = (detail.trends && detail.trends[platform]) || [];
  return h("div.detail-platform",
    h("div", { style: { flex: "1", minWidth: "0" } },
      h("div", { style: { display: "flex", alignItems: "center", gap: "8px", marginBottom: "8px" } },
        platformDot(platform),
        h("span", { style: { fontWeight: "600", fontSize: "var(--fs-sm)" } }, pLabel(platform)),
        h("a.btn.btn-sm.btn-ghost", { href: cell.url, target: "_blank", rel: "noopener",
          style: { marginLeft: "auto", padding: "3px 8px" } }, icon(ICONS.external), "Open")),
      h("div.detail-metrics",
        dMetric("Views", m.views, false),
        dMetric("Likes", m.likes, false),
        dMetric("Shares", m.shares, false),
        dMetric("Comments", m.comments, false)),
      trend.length > 1
        ? h("div", { style: { marginTop: "10px", height: "32px" } },
            sparkline(trend, { color: pColor(platform), height: 32 }))
        : null));
}

export function closeDrawer() {
  if (drawerEls) {
    drawerEls.forEach((el) => el.remove());
    drawerEls = null;
  }
  if (escHandler) {
    document.removeEventListener("keydown", escHandler);
    escHandler = null;
  }
}

function currentQueryWith(patch) {
  const params = new URLSearchParams(location.hash.split("?")[1] || "");
  const q = Object.fromEntries(params.entries());
  return { ...q, ...patch };
}

// ---- skeleton -------------------------------------------------------------
function skeleton() {
  return h("div.page",
    h("div.topbar", h("div", skLine("130px"), skLine("260px"))),
    h("div.matrix-toolbar", skLine("200px")),
    h("div.card.card-pad",
      ...[0, 1, 2, 3, 4, 5].map(() =>
        h("div", { style: { display: "flex", gap: "16px", alignItems: "center", padding: "10px 0" } },
          h("div.skeleton", { style: { width: "46px", height: "46px", borderRadius: "9px" } }),
          h("div", { style: { flex: "1" } }, skLine("60%")),
          skLine("40px"), skLine("40px"), skLine("40px"), skLine("60px")))));
}
