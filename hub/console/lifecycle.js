// Shared helpers for the three local pages (HR simulator, hub console, app
// admin). Each program serves its own copy; a test checks the copies match.
//
// Pages build the DOM with h() instead of innerHTML, so text from the data
// (names, roles, error messages) is always shown as text and never run as HTML.
"use strict";

/** Create an element. attrs: properties or "on<event>" handlers; children: nodes or text. */
function h(tag, attrs, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs || {})) {
    if (value === undefined || value === null || value === false) continue;
    if (key.startsWith("on") && typeof value === "function") {
      node.addEventListener(key.slice(2), value);
    } else if (key === "class") {
      node.className = value;
    } else if (key === "dataset") {
      Object.assign(node.dataset, value);
    } else if (key in node && typeof value !== "string") {
      node[key] = value;
    } else {
      node.setAttribute(key, value === true ? "" : String(value));
    }
  }
  for (const child of children.flat(Infinity)) {
    if (child === undefined || child === null || child === false) continue;
    node.append(child instanceof Node ? child : document.createTextNode(String(child)));
  }
  return node;
}

/** Replace a container's content. */
function render(container, ...children) {
  container.replaceChildren(...children.flat(Infinity).filter((c) => c !== null && c !== undefined && c !== false));
}

/** Call a JSON API. Throws an Error with the server's message on failure. */
async function api(path, { method = "GET", body } = {}) {
  const options = { method, headers: { Accept: "application/json" } };
  if (method !== "GET") {
    // Every change is sent as JSON, even with nothing to say: the servers refuse
    // other content types, which is what stops other websites from posting.
    options.headers["Content-Type"] = "application/json";
    options.body = JSON.stringify(body ?? {});
  }
  let response;
  try {
    response = await fetch(path, options);
  } catch (error) {
    throw new Error(`Could not reach ${path}: is it running?`);
  }
  const text = await response.text();
  let data = null;
  try {
    data = text ? JSON.parse(text) : null;
  } catch {
    data = { error: text.slice(0, 300) };
  }
  if (!response.ok) {
    const message = (data && (data.error || data.detail || data.title)) || `HTTP ${response.status}`;
    const error = new Error(message);
    error.status = response.status;
    error.data = data;
    throw error;
  }
  return data;
}

/** Show a short message in the corner. */
function toast(message, bad = false) {
  let holder = document.getElementById("toast");
  if (!holder) {
    holder = h("div", { id: "toast", role: "status", "aria-live": "polite" });
    document.body.append(holder);
  }
  const item = h("div", { class: bad ? "msg bad" : "msg" }, message);
  holder.append(item);
  setTimeout(() => item.remove(), bad ? 9000 : 5000);
}

/** Run an async action from a button, disabling it meanwhile and reporting errors. */
async function act(button, action, success) {
  if (button) button.disabled = true;
  try {
    const result = await action();
    if (success) toast(typeof success === "function" ? success(result) : success);
    return result;
  } catch (error) {
    toast(error.message, true);
    return undefined;
  } finally {
    if (button) button.disabled = false;
  }
}

/** A status pill. kind: ok, warn, bad, muted or empty for the accent colour. */
function pill(text, kind = "") {
  return h("span", { class: `pill ${kind}`.trim() }, text);
}

/** A list of role names as pills. */
function roles(list) {
  const names = [...(list || [])].sort();
  return names.length ? h("div", { class: "roles" }, names.map((r) => pill(r))) : h("span", { class: "muted" }, "none");
}

/** A timestamp in the viewer's local time, with the UTC value as a tooltip. */
function when(value) {
  if (!value) return h("span", { class: "muted" }, "-");
  const text = String(value);
  const date = new Date(/[zZ]|[+-]\d\d:?\d\d$/.test(text) ? text : `${text}Z`);
  if (Number.isNaN(date.getTime())) return text;
  return h("span", { title: date.toISOString() }, date.toLocaleString());
}

/** A table with a header row, or a muted message when there are no rows. */
function table(headers, rows, emptyText = "Nothing to show.") {
  if (!rows.length) return h("p", { class: "empty" }, emptyText);
  return h(
    "div",
    { class: "table-wrap" },
    h("table", {}, h("thead", {}, h("tr", {}, headers.map((x) => h("th", {}, x)))), h("tbody", {}, rows)),
  );
}

/** Point the header links at the other pages, using the ports from .env. */
async function wireLinks(linksPath) {
  try {
    const links = await api(linksPath);
    for (const [id, url] of Object.entries(links)) {
      const anchor = document.getElementById(`${id.replaceAll("_", "-")}-link`);
      if (anchor && url) anchor.href = url;
    }
  } catch {
    // The defaults in the HTML are right for the standard ports.
  }
}

/** Collapsible pretty-printed JSON. */
function jsonDetails(label, value) {
  if (value === null || value === undefined) return null;
  return h("details", {}, h("summary", {}, label), h("pre", { class: "json" }, JSON.stringify(value, null, 2)));
}
