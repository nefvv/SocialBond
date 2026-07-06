// Thin fetch wrapper around the JSON API.

async function request(method, path, body) {
  const opts = { method, headers: {} };
  if (body !== undefined) {
    opts.headers["Content-Type"] = "application/json";
    opts.body = JSON.stringify(body);
  }
  let res;
  try {
    res = await fetch(path, opts);
  } catch (e) {
    throw new ApiError(0, "Network error — is the server running?");
  }
  let data = null;
  const text = await res.text();
  if (text) {
    try {
      data = JSON.parse(text);
    } catch (e) {
      data = { raw: text };
    }
  }
  if (!res.ok) {
    throw new ApiError(res.status, (data && data.error) || `Request failed (${res.status})`);
  }
  return data;
}

export class ApiError extends Error {
  constructor(status, message) {
    super(message);
    this.status = status;
  }
}

export const api = {
  health: () => request("GET", "/api/health"),
  accounts: () => request("GET", "/api/accounts"),
  connect: (p) => request("POST", `/api/accounts/${p}/connect`),
  reauth: (p) => request("POST", `/api/accounts/${p}/reauth`),
  disconnect: (p) => request("POST", `/api/accounts/${p}/disconnect`),
  simulateExpiry: (p) => request("POST", `/api/accounts/${p}/simulate-expiry`),
  analytics: () => request("GET", "/api/analytics"),
  refreshAll: () => request("POST", "/api/refresh"),
  videos: (sort, filter, platform, format) =>
    request("GET", `/api/videos?sort=${encodeURIComponent(sort)}&filter=${encodeURIComponent(filter)}` +
      `&platform=${encodeURIComponent(platform || "")}&format=${encodeURIComponent(format || "all")}`),
  video: (id) => request("GET", `/api/videos/${id}`),
  reconcile: () => request("GET", "/api/reconcile"),
  confirmProposal: (id) => request("POST", `/api/reconcile/proposals/${id}/confirm`),
  rejectProposal: (id) => request("POST", `/api/reconcile/proposals/${id}/reject`),
  createWorkFromCandidate: (id) => request("POST", `/api/reconcile/candidates/${id}/create-work`),
  dismissCandidate: (id) => request("POST", `/api/reconcile/candidates/${id}/dismiss`),
  activity: (limit) => request("GET", `/api/activity?limit=${limit || 60}`),
  reset: () => request("POST", "/api/demo/reset"),
  seed: () => request("POST", "/api/demo/seed"),
  startFresh: () => request("POST", "/api/demo/start-fresh"),
  credentials: () => request("GET", "/api/credentials"),
  saveCredentials: (p, body) => request("POST", `/api/accounts/${p}/credentials`, body),
  clearCredentials: (p) => request("POST", `/api/accounts/${p}/credentials/clear`),
  importVideos: (p) => request("POST", `/api/accounts/${p}/import`),
  importInstagramExport: (files) =>
    request("POST", "/api/accounts/instagram/import-export", { files }),
};
