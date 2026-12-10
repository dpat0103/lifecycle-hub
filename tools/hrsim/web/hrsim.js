// The HR simulator page: lists workers and drives HR actions through /api.
"use strict";

const state = { workers: [], departments: [], jobs: [], directory: [] };

function option(value, selected) {
  return h("option", { value, selected: value === selected }, value);
}

function statusPill(status) {
  return pill(status, { active: "ok", leave: "warn", terminated: "muted" }[status] || "");
}

async function loadReference() {
  const reference = await api("/api/reference");
  state.departments = reference.departments;
  state.jobs = reference.jobs;
  const form = document.getElementById("hire-form");
  render(form.department, reference.departments.map((d) => option(d)));
  render(form.job, reference.jobs.map((j) => option(j)));
  render(
    document.getElementById("bad-rows"),
    reference.bad_row_kinds.map((kind) =>
      h("label", { class: "field" }, h("span", {}, h("input", { type: "checkbox", value: kind }), " ", kind.replaceAll("_", " "))),
    ),
  );
}

async function loadWorkers() {
  state.workers = await api("/api/workers");
  renderWorkers();
}

async function loadDirectory() {
  state.directory = await api("/api/directory");
  renderDirectory();
}

function transferControls(worker) {
  const department = h("select", { "aria-label": "New department" }, state.departments.map((d) => option(d, worker.department)));
  const job = h("select", { "aria-label": "New job" }, state.jobs.map((j) => option(j, worker.job_code)));
  const button = h("button", { class: "small", type: "button" }, "Transfer");
  button.addEventListener("click", () =>
    act(
      button,
      () => api(`/api/workers/${worker.worker_id}/transfer`, { method: "POST", body: { department: department.value, job: job.value } }),
      (w) => `${w.worker_id} moved to ${w.department} ${w.job_code} (version ${w.version}).`,
    ).then(loadWorkers),
  );
  return [department, job, button];
}

function workerActions(worker) {
  const post = (button, path, body, message) =>
    act(button, () => api(`/api/workers/${worker.worker_id}/${path}`, { method: "POST", body }), message).then(() =>
      Promise.all([loadWorkers(), loadDirectory()]),
    );
  const button = (label, kind, handler) => {
    const b = h("button", { class: `small ${kind}`.trim(), type: "button" }, label);
    b.addEventListener("click", () => handler(b));
    return b;
  };
  if (worker.employment_status === "terminated") {
    return [
      button("Rehire", "", (b) =>
        post(b, "rehire", {}, (w) => `${w.worker_id} rehired (version ${w.version}).`),
      ),
    ];
  }
  const leave = worker.employment_status === "leave";
  return [
    ...transferControls(worker),
    button(leave ? "End leave" : "Start leave", "quiet", (b) =>
      post(b, "leave", { on_leave: !leave }, (w) => `${w.worker_id} is now ${w.employment_status}.`),
    ),
    button("Terminate", "danger", (b) => {
      if (confirm(`Terminate ${worker.first_name} ${worker.last_name} (${worker.worker_id}) today?`)) {
        post(b, "terminate", {}, (w) => `${w.worker_id} terminated (version ${w.version}).`);
      }
    }),
  ];
}

function renderWorkers() {
  const text = document.getElementById("filter").value.trim().toLowerCase();
  const status = document.getElementById("status-filter").value;
  const shown = state.workers.filter((w) => {
    if (status && w.employment_status !== status) return false;
    if (!text) return true;
    return [w.worker_id, w.first_name, w.last_name, w.work_email, w.department, w.job_code]
      .join(" ")
      .toLowerCase()
      .includes(text);
  });
  render(
    document.getElementById("workers"),
    h("p", { class: "muted" }, `${shown.length} of ${state.workers.length} workers`),
    table(
      ["Worker", "Name", "Email", "Dept", "Job", "Status", "Version", "Changed", "Actions"],
      shown.map((w) =>
        h(
          "tr",
          {},
          h("td", { class: "mono" }, w.worker_id),
          h("td", {}, `${w.first_name} ${w.last_name}`),
          h("td", { class: "mono" }, w.work_email),
          h("td", {}, w.department),
          h("td", {}, w.job_code),
          h("td", {}, statusPill(w.employment_status), w.end_date ? h("div", { class: "muted" }, `ends ${w.end_date}`) : null),
          h("td", { class: "num" }, w.version),
          h("td", {}, when(w.last_modified_at)),
          h("td", {}, h("div", { class: "actions" }, workerActions(w))),
        ),
      ),
      "No workers match.",
    ),
  );
}

function renderDirectory() {
  render(
    document.getElementById("directory"),
    table(
      ["Account", "Display name", "Object ID", "Enabled", ""],
      state.directory.map((u) => {
        const toggle = h("button", { class: "small quiet", type: "button" }, u.account_enabled ? "Disable" : "Enable");
        toggle.addEventListener("click", () =>
          act(
            toggle,
            () => api(`/api/directory/${encodeURIComponent(u.user_principal_name)}/enabled`, { method: "POST", body: { enabled: !u.account_enabled } }),
            `${u.user_principal_name} ${u.account_enabled ? "disabled" : "enabled"} in the directory.`,
          ).then(loadDirectory),
        );
        return h(
          "tr",
          {},
          h("td", { class: "mono" }, u.user_principal_name),
          h("td", {}, u.display_name),
          h("td", { class: "mono muted" }, u.object_id),
          h("td", {}, u.account_enabled ? pill("enabled", "ok") : pill("disabled", "muted")),
          h("td", {}, toggle),
        );
      }),
      "The directory file is empty. Seed HR first (pwsh scripts/hr.ps1 seed).",
    ),
  );
}

document.getElementById("hire-form").addEventListener("submit", (event) => {
  event.preventDefault();
  const form = event.target;
  const body = {
    department: form.department.value,
    job: form.job.value,
    first_name: form.first_name.value,
    last_name: form.last_name.value,
    manager: form.manager.value,
    directory_account: form.directory_account.checked,
  };
  act(form.querySelector("button"), () => api("/api/hire", { method: "POST", body }), (w) =>
    `Hired ${w.first_name} ${w.last_name} as ${w.worker_id} in ${w.department}.`,
  ).then((w) => {
    if (w) {
      form.first_name.value = "";
      form.last_name.value = "";
    }
    return Promise.all([loadWorkers(), loadDirectory()]);
  });
});

document.getElementById("file-form").addEventListener("submit", (event) => {
  event.preventDefault();
  const badRows = [...document.querySelectorAll("#bad-rows input:checked")].map((i) => i.value);
  act(event.target.querySelector("button[type=submit]"), () => api("/api/drop-file", { method: "POST", body: { bad_rows: badRows } }), (r) =>
    `Dropped ${r.blob} with ${r.rows} rows.`,
  );
});

document.getElementById("filter").addEventListener("input", renderWorkers);
document.getElementById("status-filter").addEventListener("change", renderWorkers);
document.getElementById("refresh").addEventListener("click", () => Promise.all([loadWorkers(), loadDirectory()]));

wireLinks("/api/links");
loadReference()
  .then(() => Promise.all([loadWorkers(), loadDirectory()]))
  .catch((error) => toast(error.message, true));
