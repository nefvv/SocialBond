// Minimal hyperscript helper so we can build UI without innerHTML soup.
// h("div.card", {onClick}, ...children) -> HTMLElement

export function h(tag, props, ...children) {
  // tag supports "div.class1.class2" shorthand. The pre-dot segment's first
  // whitespace token is the element; any extra tokens are treated as classes
  // (so an accidental space never crashes createElement).
  const dotParts = tag.split(".");
  const headTokens = dotParts[0].trim().split(/\s+/).filter(Boolean);
  const tagName = headTokens[0] || "div";
  const classes = [...headTokens.slice(1), ...dotParts.slice(1)];
  const el = document.createElement(tagName);
  if (classes.length) el.className = classes.join(" ");

  if (props && (props.nodeType || Array.isArray(props) || typeof props !== "object")) {
    children.unshift(props);
    props = null;
  }

  if (props) {
    for (const [k, v] of Object.entries(props)) {
      if (v == null || v === false) continue;
      if (k === "class") el.className += (el.className ? " " : "") + v;
      else if (k === "html") el.innerHTML = v;
      else if (k === "style" && typeof v === "object") Object.assign(el.style, v);
      else if (k === "dataset") Object.assign(el.dataset, v);
      else if (k.startsWith("on") && typeof v === "function")
        el.addEventListener(k.slice(2).toLowerCase(), v);
      else if (k === "ref" && typeof v === "function") v(el);
      else if (v === true) el.setAttribute(k, "");
      else el.setAttribute(k, v);
    }
  }
  append(el, children);
  return el;
}

function append(el, children) {
  for (const c of children) {
    if (c == null || c === false) continue;
    if (Array.isArray(c)) append(el, c);
    else if (c.nodeType) el.appendChild(c);
    else el.appendChild(document.createTextNode(String(c)));
  }
}

export function clear(el) {
  while (el.firstChild) el.removeChild(el.firstChild);
  return el;
}

export function mount(el, ...children) {
  clear(el);
  append(el, children);
  return el;
}

// icon span from a raw SVG string (icons are static, author-controlled)
export function icon(svg, cls) {
  const span = document.createElement("span");
  span.className = "i" + (cls ? " " + cls : "");
  span.style.display = "inline-flex";
  span.innerHTML = svg;
  return span;
}
