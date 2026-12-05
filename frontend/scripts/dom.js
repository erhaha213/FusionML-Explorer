// DOM helpers. All text goes through textContent; API data is never inserted as HTML.

export function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs ?? {})) {
    if (value === undefined || value === null || value === false) continue;
    if (key === "class") node.className = value;
    else if (key === "text") node.textContent = value;
    else if (key === "dataset") Object.assign(node.dataset, value);
    else if (key.startsWith("on") && typeof value === "function") node.addEventListener(key.slice(2), value);
    else if (key === "style" && typeof value === "object") Object.assign(node.style, value);
    else node.setAttribute(key, value === true ? "" : String(value));
  }
  append(node, children);
  return node;
}

function append(node, children) {
  for (const child of children.flat(Infinity)) {
    if (child === null || child === undefined || child === false) continue;
    node.append(child instanceof Node ? child : document.createTextNode(String(child)));
  }
}

export function clear(node) {
  node.replaceChildren();
  return node;
}

export function show(node, ...children) {
  clear(node);
  append(node, children);
  return node;
}

/** Definition list from [label, value] pairs; pairs with a null/undefined value are skipped. */
export function kv(pairs) {
  const dl = el("dl", { class: "kv" });
  for (const [label, value] of pairs) {
    if (value === null || value === undefined) continue;
    dl.append(el("dt", { text: label }), el("dd", {}, value));
  }
  return dl;
}

export function loading(text = "Loading…") {
  return el("div", { class: "loading", role: "status", text });
}

export function message(kind, title, text) {
  return el("div", { class: `msg msg--${kind}`, role: kind === "error" ? "alert" : null }, el("span", { class: "msg__title", text: title }), text ?? "");
}

/** Error box from an ApiError (or any Error), with the backend's type and message. */
export function errorBox(err, context = "Request failed") {
  const type = err?.type ? ` (${err.type})` : "";
  return message("error", `${context}${type}`, err?.message ?? String(err));
}

/** Dim a panel's contents while newer data are being fetched, with a visible note. */
export function setStale(panel, stale) {
  panel.classList.toggle("is-stale", stale);
  panel.setAttribute("aria-busy", stale ? "true" : "false");
  const body = panel.querySelector(".panel__body");
  let flag = body?.querySelector(":scope > .stale-flag");
  if (stale && body && !flag) {
    flag = el("div", { class: "stale-flag", text: "Updating for the new selection…" });
    body.prepend(flag);
  } else if (!stale && flag) {
    flag.remove();
  }
}

export function badge(kind, text, title) {
  return el("span", { class: `badge badge--${kind}`, text, title });
}
