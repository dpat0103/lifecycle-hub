// The Downstream App's admin page: lists users and makes out-of-band changes.
"use strict";

let users = [];

async function load() {
  const q = document.getElementById("filter").value.trim();
  users = await api(`/admin/api/users?q=${encodeURIComponent(q)}`);
  renderUsers();
}

function roleEditor(user) {
  const input = h("input", { placeholder: "role, e.g. tickets.admin", maxlength: 100, style: "width: 170px", "aria-label": `Role to grant ${user.userName}` });
  const add = h("button", { class: "small", type: "button" }, "Grant");
  add.addEventListener("click", () => act(add,
    () => api(`/admin/api/users/${user.id}/roles`, { method: "POST", body: { role: input.value.trim() } }),
    `Granted ${input.value.trim()} to ${user.userName} outside the hub.`).then(load));
  return h("div", { class: "row" }, input, add);
}

function roleChips(user) {
  if (!user.roles.length) return h("span", { class: "muted" }, "none");
  return h("div", { class: "roles" }, user.roles.map((role) => {
    const remove = h("button", { class: "small quiet", type: "button", title: `Remove ${role}`, "aria-label": `Remove ${role}` }, "x");
    remove.addEventListener("click", () => act(remove,
      () => api(`/admin/api/users/${user.id}/roles/${encodeURIComponent(role)}`, { method: "DELETE" }),
      `Removed ${role} from ${user.userName} outside the hub.`).then(load));
    return h("span", { class: "pill" }, role, " ", remove);
  }));
}

function renderUsers() {
  render(document.getElementById("users"),
    h("p", { class: "muted" }, `${users.length} account(s)`),
    table(["User name", "Worker (externalId)", "State", "Roles", "Grant a role", "Updated", ""], users.map((u) => {
      const toggle = h("button", { class: u.active ? "small danger" : "small", type: "button" }, u.active ? "Disable" : "Enable");
      toggle.addEventListener("click", () => act(toggle,
        () => api(`/admin/api/users/${u.id}/active`, { method: "POST", body: { active: !u.active } }),
        `${u.userName} ${u.active ? "disabled" : "enabled"} outside the hub.`).then(load));
      const history = h("button", { class: "small quiet", type: "button" }, "History");
      history.addEventListener("click", () => showHistory(u));
      return h("tr", {},
        h("td", { class: "mono" }, u.userName),
        h("td", { class: "mono" }, u.externalId || h("span", { class: "muted" }, "none (not from HR)")),
        h("td", {}, u.active ? pill("active", "ok") : pill("inactive", "muted")),
        h("td", {}, roleChips(u)),
        h("td", {}, roleEditor(u)),
        h("td", {}, when(u.updatedAt)),
        h("td", {}, h("div", { class: "actions" }, toggle, history)));
    }), "No users yet. Start the hub and let it provision HR's people."));
}

async function showHistory(user) {
  const history = await act(null, () => api(`/admin/api/users/${user.id}/history`));
  if (!history) return;
  document.getElementById("history-panel").hidden = false;
  document.getElementById("history-title").textContent = `History of ${user.userName}`;
  render(document.getElementById("history"),
    h("div", { class: "grid" },
      h("div", {}, h("h3", {}, "Account versions"), table(["From", "Until", "Active", "externalId"], history.versions.map((v) => h("tr", {},
        h("td", {}, when(v.validFrom)), h("td", {}, v.validTo ? when(v.validTo) : pill("current", "ok")),
        h("td", {}, v.active ? pill("active", "ok") : pill("inactive", "muted")), h("td", { class: "mono" }, v.externalId || "-"))))),
      h("div", {}, h("h3", {}, "Roles held"), table(["Role", "From", "Until"], history.roles.map((r) => h("tr", {},
        h("td", {}, pill(r.role)), h("td", {}, when(r.heldFrom)), h("td", {}, r.heldUntil ? when(r.heldUntil) : pill("still held", "ok"))))))));
  document.getElementById("history-panel").scrollIntoView({ behavior: "smooth" });
}

document.getElementById("create-form").addEventListener("submit", (event) => {
  event.preventDefault();
  const form = event.target;
  act(form.querySelector("button"), () => api("/admin/api/users", { method: "POST", body: { userName: form.userName.value.trim() } }),
    `Created ${form.userName.value.trim()} with no HR record: reconciliation will report it as an orphan.`).then(() => {
    form.reset();
    return load();
  });
});

let filterTimer;
document.getElementById("filter").addEventListener("input", () => {
  clearTimeout(filterTimer);
  filterTimer = setTimeout(load, 250);
});
document.getElementById("refresh").addEventListener("click", load);
load().catch((error) => toast(error.message, true));
