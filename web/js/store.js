// Global store: a tiny cache over the API plus refresh orchestration and toasts.
import { api } from "./api.js";
import { h } from "./dom.js";
import { ICONS } from "./icons.js";

export const store = {
  health: null,
  cache: {},
  refreshing: false,
  listeners: new Set(),
};

export function subscribe(fn) {
  store.listeners.add(fn);
  return () => store.listeners.delete(fn);
}
function emit(evt) {
  store.listeners.forEach((fn) => fn(evt));
}

export async function loadHealth() {
  store.health = await api.health();
  return store.health;
}

// fetch + memoise; pass {force:true} to bypass the in-memory cache
export async function get(key, fetcher, opts = {}) {
  if (!opts.force && store.cache[key]) return store.cache[key];
  const data = await fetcher();
  store.cache[key] = data;
  return data;
}

export function invalidate(...keys) {
  if (!keys.length) store.cache = {};
  for (const k of keys) delete store.cache[k];
}

// Manual refresh control (FR-7): hits the live refresh, clears caches, notifies.
export async function refreshAll() {
  if (store.refreshing) return;
  store.refreshing = true;
  emit({ type: "refresh-start" });
  try {
    const res = await api.refreshAll();
    invalidate();
    const errors = [
      ...((res.analytics && res.analytics.refresh_results) || []),
      ...((res.videos && res.videos.results) || []),
    ].filter((r) => r && r.ok === false);
    if (errors.length) {
      toast(`Refreshed with ${errors.length} platform issue(s)`, "error");
    } else {
      toast("Refreshed all platforms", "success");
    }
    emit({ type: "refresh-done", res });
    return res;
  } catch (e) {
    toast(e.message || "Refresh failed", "error");
    emit({ type: "refresh-error", error: e });
    throw e;
  } finally {
    store.refreshing = false;
  }
}

// ---- toasts ---------------------------------------------------------------
export function toast(message, kind = "info", timeout = 3800) {
  const host = document.getElementById("toast-host");
  if (!host) return;
  const ic = kind === "success" ? ICONS.check : kind === "error" ? ICONS.alert : ICONS.info;
  const el = h("div.toast.toast-" + kind, h("span.t-icon", { html: ic }), h("span", message));
  host.appendChild(el);
  let removed = false;
  const remove = () => {
    if (removed) return;
    removed = true;
    el.classList.add("out");
    setTimeout(() => el.remove(), 200);
  };
  setTimeout(remove, timeout);
  el.addEventListener("click", remove);
  return remove; // caller can dismiss early
}
