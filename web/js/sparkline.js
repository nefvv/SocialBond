// Minimal inline SVG sparkline — a single trend line with a soft area fill and an
// end dot. No axes, no gridlines: trend over chartjunk (UI-16).

export function sparkline(series, opts = {}) {
  const data = (series || []).filter((v) => v != null);
  const w = opts.width || 160;
  const h = opts.height || 38;
  const pad = 3;
  const color = opts.color || "var(--accent)";
  const ns = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(ns, "svg");
  svg.setAttribute("viewBox", `0 0 ${w} ${h}`);
  svg.setAttribute("preserveAspectRatio", "none");
  svg.setAttribute("width", "100%");
  svg.setAttribute("height", h);
  svg.style.display = "block";
  svg.setAttribute("aria-hidden", "true");

  if (data.length < 2) return svg;

  const min = Math.min(...data);
  const max = Math.max(...data);
  const span = max - min || 1;
  const stepX = (w - pad * 2) / (data.length - 1);
  const y = (v) => h - pad - ((v - min) / span) * (h - pad * 2);
  const pts = data.map((v, i) => [pad + i * stepX, y(v)]);
  const line = pts.map((p, i) => (i ? "L" : "M") + p[0].toFixed(1) + " " + p[1].toFixed(1)).join(" ");

  const uid = "sg" + Math.random().toString(36).slice(2, 8);
  const defs = document.createElementNS(ns, "defs");
  defs.innerHTML = `<linearGradient id="${uid}" x1="0" x2="0" y1="0" y2="1">
      <stop offset="0%" stop-color="${color}" stop-opacity="0.22"/>
      <stop offset="100%" stop-color="${color}" stop-opacity="0"/></linearGradient>`;
  svg.appendChild(defs);

  const area = document.createElementNS(ns, "path");
  area.setAttribute("d", `${line} L ${pts[pts.length - 1][0].toFixed(1)} ${h} L ${pts[0][0].toFixed(1)} ${h} Z`);
  area.setAttribute("fill", `url(#${uid})`);
  svg.appendChild(area);

  const path = document.createElementNS(ns, "path");
  path.setAttribute("d", line);
  path.setAttribute("fill", "none");
  path.setAttribute("stroke", color);
  path.setAttribute("stroke-width", "1.75");
  path.setAttribute("stroke-linecap", "round");
  path.setAttribute("stroke-linejoin", "round");
  path.setAttribute("vector-effect", "non-scaling-stroke");
  svg.appendChild(path);

  if (opts.dot !== false) {
    const last = pts[pts.length - 1];
    const dot = document.createElementNS(ns, "circle");
    dot.setAttribute("cx", last[0].toFixed(1));
    dot.setAttribute("cy", last[1].toFixed(1));
    dot.setAttribute("r", "2.4");
    dot.setAttribute("fill", color);
    svg.appendChild(dot);
  }
  return svg;
}
