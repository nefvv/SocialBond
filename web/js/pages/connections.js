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
  if (ctx.query && (ctx.query.oauth || ctx.query.oauth_error)) {
    if (ctx.query.oauth === "ok") toast("Connected — real token stored", "success", 5000);
    else if (ctx.query.oauth_error) toast("Connect failed: " + decodeURIComponent(ctx.query.oauth_error), "error", 13000);
    delete ctx.query.oauth;
    delete ctx.query.oauth_error;
  }
  mount(main, skeleton());
  let accounts, recon, creds;
  try {
    accounts = await get("accounts", api.accounts);
    recon = await get("reconcile", api.reconcile);
    creds = await get("credentials", api.credentials);
  } catch (e) {
    return mount(main, h("div.page", banner({ kind: "danger", title: "Couldn't load connections", sub: e.message })));
  }
  const credBy = {};
  creds.credentials.forEach((c) => (credBy[c.platform] = c));
  const dataMode = creds.data_mode;

  const reload = () => { invalidate(); render(ctx, main); };
  const page = h("div.page",
    pageHeader("Connections", "Link your accounts, manage tokens, and back-fill old videos"),
    liveSetupCard(dataMode, reload),
    h("div.grid", { style: { gridTemplateColumns: "1fr" } },
      ...accounts.accounts.map((a) => connectionCard(a, credBy[a.platform] || {}, reload))),
    reconcileSection(recon, reload),
    appearanceCard(),
    store.health && store.health.demo_mode ? demoCard(reload) : null);

  mount(main, page);
}

// ---- bring-your-own-accounts setup ---------------------------------------
function liveSetupCard(dataMode, reload) {
  if (dataMode === "live") {
    return banner({
      kind: null,
      title: "You're using your own data",
      sub: "Demo data is off. Set up and connect each platform below.",
    });
  }
  return h("div.card.card-pad", { style: { borderColor: "var(--accent)" } },
    h("div", { style: { display: "flex", alignItems: "flex-start", gap: "12px" } },
      h("span.icon", { html: ICONS.sparkle, style: { color: "var(--accent)", display: "grid", placeItems: "center", marginTop: "2px" } }),
      h("div", { style: { flex: "1" } },
        h("div", { style: { fontWeight: "640", marginBottom: "4px" } }, "Connect your own accounts"),
        h("p", { style: { color: "var(--text-muted)", fontSize: "var(--fs-sm)", margin: "0 0 14px", maxWidth: "640px" } },
          "You're viewing demo data. To use your real accounts you'll create a developer app on each platform and paste its credentials into the card below (expand “Set up real API access”). Start by clearing the demo content."),
        h("button.btn.btn-primary.btn-sm", {
          onClick: async () => {
            if (!confirm("This clears the demo data so you can add your own accounts. Continue?")) return;
            try {
              await api.startFresh();
              invalidate();
              toast("Demo data cleared — add your accounts below", "success");
              reload();
            } catch (e) { toast(e.message, "error"); }
          },
        }, "Start fresh — clear demo data"))));
}

// ---- connection cards -----------------------------------------------------
function connectionCard(a, cred, reload) {
  const live = !!cred.live;
  const expiryNote = () => {
    if (a.status === "disconnected") return live ? "Ready to connect" : "Not connected";
    if (a.status === "expired") return "Token expired — re-authorize to resume";
    if (a.token_expires_at) {
      const days = Math.round((new Date(a.token_expires_at) - Date.now()) / 86400000);
      return days > 0 ? `Token valid · ~${days} day${days === 1 ? "" : "s"} left` : "Token expiring";
    }
    return "Connected";
  };

  return h("div.card",
    h("div.conn-card",
      avatar(a.label, a.connected || a.status === "expired" ? pColor(a.platform) : "var(--text-faint)"),
      h("div.conn-info",
        h("div.conn-name", a.label,
          a.handle ? h("span", { style: { color: "var(--text-faint)", fontWeight: "400", marginLeft: "8px", fontSize: "var(--fs-sm)" } }, a.handle) : null,
          live ? badge("Live API", "accent") : badge("Demo")),
        h("div.conn-meta",
          statusBadge(a.status),
          h("span", expiryNote()),
          a.last_refreshed_at && a.status !== "disconnected"
            ? h("span", { style: { color: "var(--text-faint)" } }, "· refreshed " + relativeTime(a.last_refreshed_at))
            : null)),
      h("div.conn-actions", ...connActions(a, cred, reload))),
    credentialPanel(a, cred, reload));
}

function connActions(a, cred, reload) {
  const acts = [];
  if (a.platform === "instagram") {
    acts.push(h("button.btn.btn-sm" + (a.status === "connected" ? ".btn-ghost" : ""), {
      title: "No developer app needed — import the JSON files from Instagram's “Download your information” (Accounts Center). Already-tracked videos are never doubled up.",
      onClick: () => doExportImport(reload),
    }, icon(ICONS.arrowUp), "Import data export…"));
  }
  if (a.status === "connected") {
    if (cred.live) {
      acts.push(h("button.btn.btn-sm.btn-primary", { onClick: () => doImport(a, reload) },
        icon(ICONS.videos), "Import my videos"));
    }
    if (store.health && store.health.demo_mode && !cred.live) {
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
    const canConnect = !cred.live || (cred.configured && cred.has_secret);
    acts.push(h("button.btn.btn-sm.btn-primary",
      { disabled: !canConnect, title: canConnect ? "" : "Add API credentials first",
        onClick: () => doConnect(a, reload, false) },
      icon(ICONS.link), cred.live ? "Connect (real)" : "Connect"));
  }
  return acts;
}

// expandable developer-credentials form (real API access)
function credentialPanel(a, cred, reload) {
  const platform = a.platform;
  const idLabel = platform === "tiktok" ? "Client Key" : platform === "instagram" ? "App ID" : "Client ID";
  const secretLabel = platform === "instagram" ? "App Secret" : "Client Secret";
  const redirect = cred.redirect_uri || "";

  const idInput = h("input.field", { type: "text", value: cred.client_id || "",
    placeholder: `Paste your ${idLabel}`, autocomplete: "off", spellcheck: "false" });
  const secretInput = h("input.field", { type: "password", autocomplete: "off",
    placeholder: cred.has_secret ? "•••••• (leave blank to keep current)" : `Paste your ${secretLabel}` });
  const redirectInput = h("input.field", { type: "text", value: redirect,
    autocomplete: "off", spellcheck: "false" });

  const redirectHint = platform === "tiktok"
    ? "TikTok rejects localhost. Host the bridge page on your own https domain (see guide), then put that URL here AND in TikTok — they must match exactly."
    : platform === "instagram"
    ? "Instagram requires an https redirect. Reuse the same bridge page URL you host for TikTok — put it here AND in the Meta portal, byte-for-byte."
    : "Register this exact URL in the developer portal. Use the Copy button so it matches exactly.";

  const save = h("button.btn.btn-sm.btn-primary", {
    onClick: async () => {
      const cid = idInput.value.trim();
      if (!cid) { toast(`Enter the ${idLabel}`, "error"); return; }
      try {
        await api.saveCredentials(platform, {
          client_id: cid, client_secret: secretInput.value.trim(),
          redirect_uri: redirectInput.value.trim() || redirect });
        invalidate();
        toast(`${a.label} credentials saved — now click “Connect (real)”`, "success", 6000);
        reload();
      } catch (e) { toast(e.message, "error"); }
    },
  }, cred.configured ? "Update credentials" : "Save & enable live");

  return h("details.cred-panel", { open: false },
    h("summary.cred-summary",
      icon(ICONS.plug),
      h("span", cred.live ? "Real API access · configured" : "Set up real API access"),
      icon(ICONS.chevronDown, "cred-chevron")),
    h("div.cred-body",
      h("label.cred-label", "Redirect URI"),
      h("div.copy-row",
        redirectInput,
        h("button.btn.btn-sm", { onClick: () => copy(redirectInput.value) }, "Copy")),
      h("div.cred-hint", { style: { marginTop: "5px" } }, redirectHint),
      h("label.cred-label", idLabel),
      idInput,
      h("label.cred-label", secretLabel),
      secretInput,
      h("div", { style: { display: "flex", gap: "8px", marginTop: "12px", alignItems: "center" } },
        save,
        cred.configured
          ? h("button.btn.btn-sm.btn-ghost.btn-danger", {
              onClick: async () => {
                if (!confirm(`Remove ${a.label} API credentials and disconnect?`)) return;
                await api.clearCredentials(platform); invalidate();
                toast(`${a.label} reverted to demo`, "info"); reload();
              },
            }, "Remove")
          : null,
        h("a.cred-doclink", { href: docUrl(platform), target: "_blank", rel: "noopener" },
          "Where do I get these?", icon(ICONS.external)))));
}

function docUrl(platform) {
  return {
    tiktok: "https://developers.tiktok.com/apps",
    instagram: "https://developers.facebook.com/apps",
    youtube: "https://console.cloud.google.com/apis/credentials",
  }[platform];
}

function copy(text) {
  if (navigator.clipboard) navigator.clipboard.writeText(text).then(
    () => toast("Copied", "success", 1500), () => {});
}

async function doImport(a, reload) {
  const dismiss = toast(`Importing your ${a.label} videos… ${a.platform === "tiktok"
    ? "TikTok allows only 6 requests/min, so this can take a minute — it waits automatically."
    : "this can take a moment."}`, "info", 120000);
  try {
    const res = await api.importVideos(a.platform);
    if (dismiss) dismiss();
    invalidate();
    const took = res.elapsed_seconds > 5 ? ` in ${Math.round(res.elapsed_seconds)}s` : "";
    toast(`Imported ${res.imported} video${res.imported === 1 ? "" : "s"} from ${a.label}${took}` +
      (res.updated ? `, matched ${res.updated} from your earlier export import` : "") +
      (res.skipped ? ` (${res.skipped} already tracked)` : ""), "success", 8000);
    reload();
  } catch (e) {
    if (dismiss) dismiss();
    toast(e.message, "error", 9000);
  }
}

// Import videos from Instagram's official data export (Accounts Center →
// "Download your information" → JSON). Works without any API credentials;
// the server skips videos that are already tracked, from either source.
function doExportImport(reload) {
  const input = h("input", { type: "file", accept: ".json,application/json", multiple: true });
  input.onchange = async () => {
    const files = [...input.files];
    if (!files.length) return;
    const payload = [];
    for (const f of files) payload.push({ name: f.name, text: await f.text() });
    const dismiss = toast("Importing your Instagram data export…", "info", 60000);
    try {
      const res = await api.importInstagramExport(payload);
      if (dismiss) dismiss();
      invalidate();
      if (!res.total) {
        toast("No videos found in those files — pick posts_1.json and/or reels.json from the export's your_instagram_activity/media folder.", "error", 12000);
        return;
      }
      toast(`Imported ${res.imported} video${res.imported === 1 ? "" : "s"} from your export` +
        (res.skipped ? ` (${res.skipped} already tracked — not doubled)` : ""), "success", 8000);
      reload();
    } catch (e) {
      if (dismiss) dismiss();
      toast(e.message, "error", 10000);
    }
  };
  input.click();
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
