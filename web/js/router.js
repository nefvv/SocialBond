// Hash router. Routes look like "#/videos?v=3".

export function parseHash() {
  let raw = location.hash.replace(/^#\/?/, "");
  const [path, qs] = raw.split("?");
  const query = {};
  if (qs) {
    for (const pair of qs.split("&")) {
      const [k, v] = pair.split("=");
      query[decodeURIComponent(k)] = decodeURIComponent(v || "");
    }
  }
  return { path: path || "overview", query };
}

export function navigate(path, query) {
  let hash = "#/" + path;
  if (query && Object.keys(query).length) {
    hash += "?" + Object.entries(query)
      .map(([k, v]) => `${encodeURIComponent(k)}=${encodeURIComponent(v)}`)
      .join("&");
  }
  if (location.hash === hash) {
    window.dispatchEvent(new HashChangeEvent("hashchange"));
  } else {
    location.hash = hash;
  }
}

export function onRoute(cb) {
  window.addEventListener("hashchange", () => cb(parseHash()));
  cb(parseHash());
}
