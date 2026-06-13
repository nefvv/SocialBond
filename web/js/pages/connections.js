// Connections / Settings: per-platform OAuth lifecycle (FR-1..4), the one-time
// back-fill reconciliation flow (FR-12 / §4), appearance, and demo utilities.
import { h, mount, icon } from "../dom.js";
import { api } from "../api.js";
import { store, get, invalidate, toast } from "../store.js";
import { navigate } from "../router.js";
import { ICONS } from "../icons.js";
import { relativeTime, shortDate } from "../format.js";
import {
  pColor, pLabel, avatar, statusBadge, badge, banner, platformDot, platformTag,
  sectionTitle, skLine, skBlock,
} from "../components.js";
import { currentTheme, setTheme } from "../theme.js";
import { pageHeader } from "../ui.js";

export async function render(ctx, main) {
  mount(main, skeleton());
  let accounts, recon;
  try {
    accounts = await get("accounts", api.accounts);
    recon = await get("reconcile", api.reconcile);
  } catch (e) {
    return mount(main, h("div.page", banner({ kind: "danger", title: "Couldn't load connections", sub: e.message })));
  }

  const reload = () => { invalidate(); render(ctx, main); };
  const page = h("div.page",
    pageHeader("Connections", "Link your accounts, manage tokens, and back-fill old videos"),
    h("div.grid", { style: { gridTemplateColumns: "1fr" } },
      ...accounts.accounts.map((a) => connectionCard(a, reload))),
    reconcileSection(recon, reload),
    appearanceCard(),
    store.health && store.health.demo_mode ? demoCard(reload) : null);

  mount(main, page);
}

// ---- connection cards -----------------------------------------------------
function connectionCard(a, reload) {
  const expiryNote = () => {
    if (a.status === "disconnected") return "Not connected";
    if (a.status === "expired") return "Token expired — re-authorize to resume";
    if (a.token_expires_at) {
      const days = Math.round((new Date(a.token_expires_at) - Date.now()) / 86400000);
      return days > 0 ? `Token valid · ~${days} day${days === 1 ? "" : "s"} left` : "Token expiring";
    }
    return "Connected";
  };

  return h("div.card.conn-card",
    avatar(a.label, a.connected || a.status === "expired" ? pColor(a.platform) : "var(--text-faint)"),
    h("div.conn-info",
      h("div.conn-name", a.label, a.handle ? h("span", { style: { color: "var(--text-faint)", fontWeight: "400", marginLeft: "8px", fontSize: "var(--fs-sm)" } }, a.handle) : null),
      h("div.conn-meta",
        statusBadge(a.status),
        h("span", expiryNote()),
        a.last_refreshed_at && a.status !== "disconnected"
          ? h("span", { style: { color: "var(--text-faint)" } }, "· refreshed " + relativeTime(a.last_refreshed_at))
          : null)),
    h("div.conn-actions", ...connActions(a, reload)));
}

function connActions(a, reload) {
  const acts = [];
  if (a.status === "connected") {
    if (store.health && store.health.demo_mode) {
      acts.push(h("button.btn.btn-sm.btn-ghost", {
        title: "Demo: make this token look expired",
        onClick: async () => { await api.simulateExpiry(a.platform); toast(`${a.label} token expired (demo)`, "info"); reload(); },
      }, "Expire"));
    }
    acts.push(h("button.btn.btn-sm.btn-danger", { onClick: () => doDisconnect(a, reload) }, "Disconnect"));
  } else if (a.status === "expired") {
    acts.push(h("button.btn.btn-sm.btn-primary", { onClick: () => doConnect(a, reload, true) }, icon(ICONS.refresh), "Re-authorize"));
    acts.push(h("button.btn.btn-sm.btn-danger.btn-ghost", { onClick: () => doDisconnect(a, reload) }, "Remove"));
  } else {
    acts.push(h("button.btn.btn-sm.btn-primary", { onClick: () => doConnect(a, reload, false) }, icon(ICONS.link), "Connect"));
  }
  return acts;
}

async function doConnect(a, reload, isReauth) {
  try {
    const res = isReauth ? await api.reauth(a.platform) : await api.connect(a.platform);
    if (res && res.authorize_url) {
      window.location.href = res.authorize_url; // real OAuth redirect
      return;
    }
    toast(`${a.label} ${isReauth ? "re-authorized" : "connected"}`, "success");
    reload();
  } catch (e) {
    toast(e.message || "Connection failed", "error");
  }
}

async function doDisconnect(a, reload) {
  try {
    await api.disconnect(a.platform);
    toast(`${a.label} disconnected`, "info");
    reload();
  } catch (e) {
    toast(e.message, "error");
  }
}

// ---- reconciliation (back-fill) -------------------------------------------
function reconcileSection(recon, reload) {
  const wrap = h("div", sectionTitle("Back-fill · reconcile existing videos"));
  if (!recon.proposals.length && !recon.unmatched.length) {
    wrap.appendChild(h("div.card.card-pad",
      h("div", { style: { display: "flex", gap: "12px", alignItems: "center", color: "var(--text-muted)" } },
        h("span.icon", { html: ICONS.check, style: { color: "var(--success)" } }),
        h("div",
          h("div", { style: { fontWeight: "550", color: "var(--text)" } }, "All caught up"),
          h("div", { style: { fontSize: "var(--fs-sm)" } }, "No pre-existing videos are waiting to be matched.")))));
    return wrap;
  }

  wrap.appendChild(h("p", { style: { color: "var(--text-muted)", fontSize: "var(--fs-sm)", margin: "0 0 14px", maxWidth: "640px" } },
    "Videos you posted before connecting are matched across platforms by title, duration and date. Confirm a match to merge them into one canonical video — you always have the final say."));

  recon.proposals.forEach((p) => wrap.appendChild(proposalCard(p, reload)));

  if (recon.unmatched.length) {
    wrap.appendChild(h("div.card", { style: { marginTop: "14px" } },
      h("div.card-head", h("h3", "Unmatched videos"),
        badge(`${recon.unmatched.length} distinct`, null)),
      ...recon.unmatched.map((c) => unmatchedRow(c, reload))));
  }
  return wrap;
}

function proposalCard(p, reload) {
  const bandKind = p.band === "high" ? "success" : p.band === "mid" ? "warning" : null;
  const bandLabel = p.band === "high" ? "Confident match" : p.band === "mid" ? "Possible match — review" : "Weak";
  return h("div.card.recon-proposal", { style: { marginBottom: "14px" } },
    h("div.recon-head",
      badge(bandLabel, bandKind),
      h("div", { style: { display: "flex", alignItems: "center", gap: "8px", flex: "1" } },
        h("span", { style: { fontSize: "var(--fs-sm)", color: "var(--text-muted)" } }, "Confidence"),
        h("span.score-meter", h("span", { style: { width: Math.round(p.score * 100) + "%" } })),
        h("b", { style: { fontVariantNumeric: "tabular-nums", fontSize: "var(--fs-sm)" } }, Math.round(p.score * 100) + "%")),
      h("span", { style: { color: "var(--text-faint)", fontSize: "var(--fs-xs)" } }, `${p.members.length} platforms`)),
    h("div.recon-members",
      ...p.members.map((m) =>
        h("div.recon-member",
          h("div.rm-head", platformTag(m.platform)),
          h("div.rm-title", m.title),
          h("div.rm-meta", `${m.duration_seconds}s · ${shortDate(m.published_at)}`)))),
    h("div.recon-scores",
      scoreItem("Title", p.scores.title),
      scoreItem("Duration", p.scores.duration),
      scoreItem("Upload date", p.scores.date),
      p.scores.fingerprint != null ? scoreItem("Fingerprint", p.scores.fingerprint) : null),
    h("div.recon-foot",
      h("button.btn.btn-sm.btn-ghost", { onClick: () => rejectProposal(p.id, reload) }, "Not a match"),
      h("button.btn.btn-sm.btn-primary", { onClick: () => confirmProposal(p.id, reload) },
        icon(ICONS.check), "Confirm match")));
}

function scoreItem(label, value) {
  return h("span.recon-score",
    h("span", { style: { color: "var(--text-muted)" } }, label + " "),
    h("b", value == null ? "—" : Math.round(value * 100) + "%"));
}

function unmatchedRow(c, reload) {
  return h("div", { style: { display: "flex", alignItems: "center", gap: "12px", padding: "12px 18px", borderTop: "1px solid var(--border)" } },
    platformTag(c.platform),
    h("div", { style: { flex: "1", minWidth: "0" } },
      h("div.video-title", c.title),
      h("div.video-sub", `${c.duration_seconds}s · ${shortDate(c.published_at)}`)),
    h("button.btn.btn-sm", { onClick: () => createWork(c.id, reload) }, "Track as video"),
    h("button.btn.btn-sm.btn-ghost", { onClick: () => dismissCandidate(c.id, reload), "aria-label": "Dismiss" }, icon(ICONS.trash)));
}

async function confirmProposal(id, reload) {
  try { await api.confirmProposal(id); invalidate(); toast("Match confirmed — new canonical video created", "success"); reload(); }
  catch (e) { toast(e.message, "error"); }
}
async function rejectProposal(id, reload) {
  try { await api.rejectProposal(id); invalidate(); toast("Marked as distinct", "info"); reload(); }
  catch (e) { toast(e.message, "error"); }
}
async function createWork(id, reload) {
  try { await api.createWorkFromCandidate(id); invalidate(); toast("Tracked as its own video", "success"); reload(); }
  catch (e) { toast(e.message, "error"); }
}
async function dismissCandidate(id, reload) {
  try { await api.dismissCandidate(id); invalidate(); toast("Dismissed", "info"); reload(); }
  catch (e) { toast(e.message, "error"); }
}

// ---- appearance + demo ----------------------------------------------------
function appearanceCard() {
  const theme = currentTheme();
  const card = h("div.card", { style: { marginTop: "30px" } },
    h("div.card-head", h("h2", "Settings")),
    h("div.settings-row",
      h("div",
        h("div.s-label", "Appearance"),
        h("div.s-desc", "Follows your operating system by default.")),
      h("div.seg",
        themeBtn("Light", "light", theme),
        themeBtn("Dark", "dark", theme))),
    h("div.settings-row",
      h("div",
        h("div.s-label", "Activity & rate limits"),
        h("div.s-desc", "See every platform API call and current quota usage.")),
      h("button.btn.btn-sm", { onClick: () => navigate("activity") }, "Open activity")),
    h("div.settings-row",
      h("div",
        h("div.s-label", "Data mode"),
        h("div.s-desc", store.health && store.health.demo_mode
          ? "Demo mode — synthesised data, no credentials needed."
          : "Live mode — connected to real platform APIs.")),
      badge(store.health && store.health.demo_mode ? "Demo" : "Live", store.health && store.health.demo_mode ? "accent" : "success")));
  return card;
}

function themeBtn(label, value, current) {
  return h("button" + (value === current ? ".active" : ""), {
    onClick: (e) => { setTheme(value); e.target.closest(".seg").querySelectorAll("button").forEach((b) => b.classList.remove("active")); e.target.classList.add("active"); },
  }, label);
}

function demoCard(reload) {
  return h("div.card", { style: { marginTop: "16px" } },
    h("div.card-head", h("h2", "Demo utilities"), badge("Demo only", "accent")),
    h("div.settings-row",
      h("div",
        h("div.s-label", "Reset to first-run"),
        h("div.s-desc", "Clear all data to preview the empty onboarding state.")),
      h("button.btn.btn-sm.btn-danger", {
        onClick: async () => { await api.reset(); invalidate(); toast("Reset to first-run", "info"); navigate("overview"); },
      }, "Reset")),
    h("div.settings-row",
      h("div",
        h("div.s-label", "Reload demo data"),
        h("div.s-desc", "Repopulate accounts, videos, and back-fill matches.")),
      h("button.btn.btn-sm", {
        onClick: async () => { await api.seed(); invalidate(); toast("Demo data loaded", "success"); reload(); },
      }, "Load demo data")));
}

function skeleton() {
  return h("div.page",
    h("div.topbar", h("div", skLine("150px"), skLine("280px"))),
    h("div.grid", { style: { gridTemplateColumns: "1fr" } },
      ...[0, 1, 2].map(() => h("div.card.card-pad", skBlock(64)))));
}
