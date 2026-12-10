// The hub operator console. Each view reads /api/console/*; actions call the
// hub's operator endpoints, which are audited.
"use strict";

const view = document.getElementById("view");
let refreshTimer = null;

const STATUS_KIND = {
  succeeded: "ok", active: "ok", auto_remediated: "ok", accepted: "muted", manually_resolved: "muted",
  pending: "warn", running: "warn", leave: "warn", open: "warn", unchanged: "muted",
  failed: "bad", dead_lettered: "bad", terminated: "muted", skipped: "muted",
};

function status(text) {
  return pill(text || "-", STATUS_KIND[text] || "");
}

function link(href, text, cls) {
  return h("a", { href, class: cls }, text);
}

function personLink(workerId) {
  return workerId ? link(`#person/${encodeURIComponent(workerId)}`, workerId, "mono") : h("span", { class: "muted" }, "-");
}

function traceLink(correlationId) {
  return correlationId
    ? link(`#trace/${correlationId}`, correlationId.slice(0, 8), "mono")
    : h("span", { class: "muted" }, "-");
}

function panel(title, hint, ...content) {
  return h("section", { class: "panel" }, h("h2", {}, title), hint ? h("p", { class: "hint" }, hint) : null, content);
}

function button(label, kind, handler) {
  const b = h("button", { class: kind, type: "button" }, label);
  b.addEventListener("click", () => handler(b));
  return b;
}

function tile(label, value, kind = "") {
  return h("div", { class: `tile ${kind}`.trim() }, h("div", { class: "label" }, label), h("div", { class: "value" }, value ?? 0));
}

function opsSummary(operations) {
  return (operations || []).map((o) => h("div", {}, status(o.status), " ", h("span", { class: "muted" }, `${o.app}${o.action ? ` · ${o.action}` : ""}`)));
}

function redeliverButtons(eventId, after) {
  return h(
    "div",
    { class: "actions" },
    button("Send again", "small quiet", (b) =>
      act(b, () => api(`/api/events/${eventId}/redeliver`, { method: "POST" }),
        "Sent again. Succeeded operations are not repeated, so this shows idempotency.").then(after),
    ),
    button("Retry failed", "small", (b) =>
      act(b, () => api(`/api/events/${eventId}/redeliver?retry_failed=true`, { method: "POST" }),
        (r) => `Sent again with ${r.operations_reset} failed operation(s) made pending.`).then(after),
    ),
  );
}

// --- Views -------------------------------------------------------------------

async function overview() {
  const data = await api("/api/console/overview");
  const people = data.people_by_status || {};
  const ops = data.operations_by_status || {};
  const findings = Object.values(data.open_findings_by_type || {}).reduce((a, b) => a + b, 0);
  const runIngest = button("Run ingest now", "primary", (b) =>
    act(b, () => api("/api/ingest/run", { method: "POST" }), (r) =>
      r.status === "unchanged" ? "HR has no new changes." : `Ingest ${r.status}: ${r.events_created} event(s), ${r.rows_rejected} rejected row(s).`,
    ).then(route),
  );
  const runRecon = button("Run reconciliation now", "", (b) =>
    act(b, () => api("/api/reconciliation/run", { method: "POST" }), (r) =>
      `Reconciliation ${r.status}: ${r.remediated} fixed, ${Object.values(r.counts).reduce((a, c) => a + c, 0)} finding(s).`,
    ).then(route),
  );
  return [
    h("div", { class: "row", style: "margin-bottom: 16px" }, runIngest, runRecon,
      h("span", { class: "muted" }, "This page refreshes every 10 seconds.")),
    h("div", { class: "tiles", style: "margin-bottom: 16px" },
      tile("Active people", people.active),
      tile("On leave", people.leave, people.leave ? "warn" : ""),
      tile("Terminated", people.terminated),
      tile("Events (24 h)", data.events_last_24h),
      tile("Waiting to publish", data.unpublished_events, data.unpublished_events ? "warn" : ""),
      tile("Operations pending", ops.pending, ops.pending ? "warn" : ""),
      tile("Failed", ops.failed, ops.failed ? "bad" : "ok"),
      tile("Dead-lettered", ops.dead_lettered, ops.dead_lettered ? "bad" : "ok"),
      tile("Open findings", findings, findings ? "warn" : "ok"),
      tile("Rejected rows (24 h)", data.rejections_last_24h, data.rejections_last_24h ? "warn" : ""),
    ),
    h("div", { class: "grid" },
      panel("Apps", "Whether each downstream app answers its health check.",
        table(["App", "Health", "URL"], (data.app_health || []).map((a) =>
          h("tr", {}, h("td", {}, a.app), h("td", {}, a.healthy ? pill("up", "ok") : pill(`down (${a.detail})`, "bad")), h("td", { class: "mono muted" }, a.url))))),
      panel("Last HR ingest", null, data.last_batch
        ? h("div", {}, status(data.last_batch.status), " ", data.last_batch.source, " ", h("span", { class: "mono muted" }, data.last_batch.source_name),
          h("p", {}, `${data.last_batch.rows_read} rows, ${data.last_batch.rows_rejected} rejected, ${data.last_batch.events_created} events · `, when(data.last_batch.started_at)),
          data.last_batch.error ? h("p", { class: "pill bad" }, data.last_batch.error) : null)
        : h("p", { class: "empty" }, "No ingest has recorded a batch yet.")),
      panel("Last reconciliation", null, data.last_reconciliation
        ? h("div", {}, status(data.last_reconciliation.status), " ", data.last_reconciliation.trigger_source, " · ", when(data.last_reconciliation.started_at),
          data.last_reconciliation.error ? h("p", { class: "pill bad" }, data.last_reconciliation.error) : null)
        : h("p", { class: "empty" }, "Reconciliation has not run yet.")),
      panel("Events by type", null, table(["Type", "Count"], Object.entries(data.events_by_type || {}).map(([k, v]) => h("tr", {}, h("td", {}, k), h("td", { class: "num" }, v))))),
    ),
  ];
}

async function peopleView(query) {
  const search = h("input", { type: "search", placeholder: "Search by name, worker ID, email or department", value: query || "", style: "min-width: 340px", "aria-label": "Search people" });
  search.addEventListener("change", () => { location.hash = `#people/${encodeURIComponent(search.value)}`; });
  const people = await api(`/api/console/people?q=${encodeURIComponent(query || "")}`);
  return panel("People", "Everyone the hub has taken in from HR, with their account in each app.",
    h("div", { class: "row", style: "margin-bottom: 8px" }, search, h("span", { class: "muted" }, `${people.length} shown`)),
    table(["Worker", "Name", "Status", "Dept / job", "HR version", "Directory", "App accounts"], people.map((p) =>
      h("tr", {},
        h("td", {}, personLink(p.hr_worker_id)),
        h("td", {}, `${p.given_name} ${p.family_name}`, h("div", { class: "muted mono" }, p.user_principal_name)),
        h("td", {}, status(p.status)),
        h("td", {}, `${p.department} / ${p.job_code}`),
        h("td", { class: "num" }, p.hr_version),
        h("td", {}, p.entra_object_id ? pill("linked", "ok") : pill("not linked", "muted")),
        h("td", {}, (p.accounts || []).map((a) => h("div", {}, a.app, " ", a.is_active ? pill("active", "ok") : pill("inactive", "muted"), " ", roles(a.roles)))),
      )), "No people match. Has HR ingest run yet?"));
}

async function personView(workerId) {
  const p = await api(`/api/console/people/${encodeURIComponent(workerId)}`);
  const reload = () => route();
  return [
    panel(`${p.given_name} ${p.family_name}`, null,
      h("div", { class: "row" }, h("span", { class: "mono" }, p.hr_worker_id), status(p.status), `${p.department} / ${p.job_code}`,
        h("span", { class: "muted" }, `HR version ${p.hr_version}`), h("span", { class: "mono muted" }, p.user_principal_name),
        p.entra_object_id ? h("span", { class: "muted" }, `directory ${p.entra_object_id}`) : pill("no directory link", "muted"))),
    h("div", { class: "grid" },
      panel("App accounts", "What the hub last saw in each app.",
        table(["App", "Account", "State", "Roles", "Seen"], p.accounts.map((a) => h("tr", {},
          h("td", {}, a.app), h("td", { class: "mono muted" }, a.account_id), h("td", {}, a.is_active ? pill("active", "ok") : pill("inactive", "muted")),
          h("td", {}, roles(a.roles)), h("td", {}, when(a.last_seen_at)))), "No accounts yet.")),
      panel("HR history", "Every version the hub took in (temporal table).",
        table(["From", "Status", "Dept / job", "Version"], p.history.map((v) => h("tr", {},
          h("td", {}, when(v.valid_from)), h("td", {}, status(v.status)), h("td", {}, `${v.department} / ${v.job_code}`), h("td", { class: "num" }, v.hr_version))))),
    ),
    panel("Events", "Each change HR made, and what happened to it in each app.",
      table(["Event", "Type", "Version", "Detected", "Trace", "Outcome", ""], p.events.map((e) => h("tr", {},
        h("td", { class: "mono" }, e.idempotency_key), h("td", {}, e.event_type), h("td", { class: "num" }, e.hr_version),
        h("td", {}, when(e.detected_at)), h("td", {}, traceLink(e.correlation_id)), h("td", {}, opsSummary(e.operations)),
        h("td", {}, redeliverButtons(e.event_id, reload)))), "No lifecycle events.")),
    panel("Operations", null, operationsTable(p.operations)),
    panel("Findings", null, findingsTable(p.findings, reload)),
    panel("Audit trail", "Newest first.", h("ul", { class: "timeline" }, p.audit.map((a) =>
      h("li", { class: /fail|dead|malformed/.test(a.action) ? "bad" : a.action === "provisioned" ? "ok" : "" },
        h("div", {}, h("strong", {}, a.action), " ", h("span", { class: "muted" }, a.component), " ", traceLink(a.correlation_id)),
        h("div", { class: "when" }, when(a.occurred_at)), jsonDetails("details", a.details))))),
  ];
}

function operationsTable(ops) {
  return table(["#", "Origin", "Event", "App", "Worker", "Action", "Status", "Tries", "Error / detail", "Trace", "Updated"], ops.map((o) => h("tr", {},
    h("td", { class: "num" }, o.operation_id), h("td", {}, o.origin), h("td", { class: "mono" }, o.idempotency_key || "-"),
    h("td", {}, o.app), h("td", {}, personLink(o.hr_worker_id)), h("td", {}, o.action || "-"), h("td", {}, status(o.status)),
    h("td", { class: "num" }, o.attempt_count),
    h("td", {}, o.last_error ? h("div", { class: "mono", style: "max-width: 360px" }, o.last_error) : null, jsonDetails("detail", o.detail)),
    h("td", {}, traceLink(o.correlation_id)), h("td", {}, when(o.updated_at)))), "No operations.");
}

async function eventsView() {
  const events = await api("/api/console/events?limit=200");
  return panel("Lifecycle events", "Newest first. Send again shows idempotency; Retry failed resends after an outage.",
    table(["#", "Event", "Worker", "Type", "Version", "Source", "Detected", "Published", "Trace", "Outcome", ""], events.map((e) => h("tr", {},
      h("td", { class: "num" }, e.event_id), h("td", { class: "mono" }, e.idempotency_key), h("td", {}, personLink(e.hr_worker_id)),
      h("td", {}, e.event_type), h("td", { class: "num" }, e.hr_version), h("td", {}, e.source),
      h("td", {}, when(e.detected_at)), h("td", {}, e.published_at ? when(e.published_at) : pill("waiting", "warn")),
      h("td", {}, traceLink(e.correlation_id)), h("td", {}, opsSummary(e.operations)), h("td", {}, redeliverButtons(e.event_id, route)))), "No events yet."));
}

async function operationsView(filter) {
  const select = h("select", { "aria-label": "Status" }, ["", "pending", "succeeded", "failed", "dead_lettered", "skipped"].map((s) =>
    h("option", { value: s, selected: s === (filter || "") }, s || "All statuses")));
  select.addEventListener("change", () => { location.hash = `#operations/${select.value}`; });
  const ops = await api(`/api/console/operations?limit=300&status=${encodeURIComponent(filter || "")}`);
  return panel("Provisioning operations", "One per event and app, plus changes reconciliation made.", h("div", { class: "row", style: "margin-bottom: 8px" }, select), operationsTable(ops));
}

async function deadLettersView() {
  const messages = await api("/api/console/dead-letters");
  return panel("Dead-letter queues", "Messages whose every delivery failed. Fix the cause (for example, start the app), then resend.",
    table(["Subscription", "Event", "Worker", "Reason", "Deliveries", "Enqueued", ""], messages.map((m) => h("tr", {},
      h("td", {}, m.subscription), h("td", {}, m.event_type ? `${m.event_type} #${m.event_id}` : h("span", { class: "muted" }, "not an event")),
      h("td", {}, personLink(m.hr_worker_id)),
      h("td", {}, m.reason || "-", m.description ? h("div", { class: "muted" }, m.description) : null),
      h("td", { class: "num" }, m.delivery_count), h("td", {}, when(m.enqueued_at)),
      h("td", {}, button("Resend", "small", (b) => act(b,
        () => api(`/api/dead-letters/${encodeURIComponent(m.subscription)}/${encodeURIComponent(m.message_id)}/resend`, { method: "POST" }),
        "Resent and removed from the dead-letter queue.").then(route))))), "The dead-letter queues are empty."));
}

async function ingestView() {
  const [batches, rejections] = await Promise.all([api("/api/console/batches?limit=50"), api("/api/console/rejections?limit=200")]);
  return [
    panel("Ingest batches", "One per run that changed something, and one per nightly file.",
      table(["Started", "Source", "Name", "Status", "Rows", "Rejected", "Events", "Error"], batches.map((b) => h("tr", {},
        h("td", {}, when(b.started_at)), h("td", {}, b.source), h("td", { class: "mono" }, b.source_name), h("td", {}, status(b.status)),
        h("td", { class: "num" }, b.rows_read), h("td", { class: "num" }, b.rows_rejected), h("td", { class: "num" }, b.events_created),
        h("td", { class: "mono" }, b.error || "")))), "No batches yet."),
    panel("Quarantined rows", "Rows that failed validation. They were not applied; HR must correct them at the source.",
      table(["Received", "Source", "Line", "Worker", "Reason", "Row"], rejections.map((r) => h("tr", {},
        h("td", {}, when(r.received_at)), h("td", {}, r.source, h("div", { class: "mono muted" }, r.source_name)), h("td", { class: "num" }, r.row_number),
        h("td", { class: "mono" }, r.hr_worker_id || "-"), h("td", {}, r.reason), h("td", {}, h("div", { class: "mono muted", style: "max-width: 420px; word-break: break-all" }, r.raw_row)))), "No rows have been quarantined.")),
  ];
}

function findingsTable(findings, after) {
  return table(["#", "Type", "Subject", "App", "Status", "Details", "Seen", ""], findings.map((f) => h("tr", {},
    h("td", { class: "num" }, f.finding_id), h("td", {}, f.finding_type.replaceAll("_", " ")),
    h("td", {}, f.hr_worker_id ? personLink(f.hr_worker_id) : h("span", { class: "mono" }, f.subject_key)),
    h("td", {}, f.app || "directory"), h("td", {}, status(f.resolution), f.resolution_note ? h("div", { class: "muted" }, f.resolution_note) : null),
    h("td", {}, jsonDetails("details", f.details)), h("td", {}, when(f.detected_at), h("div", { class: "muted" }, `runs ${f.run_id}-${f.last_seen_run_id}`)),
    h("td", {}, f.resolution === "open" ? h("div", { class: "actions" },
      button("Accept", "small quiet", (b) => closeFinding(b, f, "accept", after)),
      button("Resolved", "small quiet", (b) => closeFinding(b, f, "resolve", after))) : null))), "No findings.");
}

function closeFinding(b, finding, action, after) {
  const note = prompt(action === "accept"
    ? "Why is this difference acceptable? (kept with the finding)"
    : "How was this fixed outside the hub? (kept with the finding)");
  if (note === null) return;
  act(b, () => api(`/api/findings/${finding.finding_id}/${action}`, { method: "POST", body: { note } }),
    action === "accept" ? "Finding accepted." : "Finding marked resolved.").then(after);
}

async function reconciliationView(filter) {
  const select = h("select", { "aria-label": "Resolution" }, ["open", "auto_remediated", "accepted", "manually_resolved", ""].map((s) =>
    h("option", { value: s, selected: s === (filter === "all" ? "" : filter ?? "open") }, s ? s.replaceAll("_", " ") : "All findings")));
  select.addEventListener("change", () => { location.hash = `#reconciliation/${select.value || "all"}`; });
  const resolution = filter === "all" ? "" : filter ?? "open";
  const [findings, runs] = await Promise.all([api(`/api/console/findings?limit=300&resolution=${encodeURIComponent(resolution)}`), api("/api/console/runs?limit=30")]);
  const run = button("Run reconciliation now", "primary", (b) => act(b, () => api("/api/reconciliation/run", { method: "POST" }),
    (r) => `Run ${r.run_id ?? ""} ${r.status}: ${r.remediated} fixed, ${r.closed} closed.`).then(route));
  return [
    panel("Findings", "Role drift and active leavers are fixed automatically; everything else waits for a person (ADR 0013).",
      h("div", { class: "row", style: "margin-bottom: 8px" }, run, select), findingsTable(findings, route)),
    panel("Runs", null, table(["Run", "Trigger", "Status", "Started", "Orphan", "Leaver active", "Role drift", "Missing", "Directory", "Error"], runs.map((r) => h("tr", {},
      h("td", { class: "num" }, r.run_id), h("td", {}, r.trigger_source), h("td", {}, status(r.status)), h("td", {}, when(r.started_at)),
      h("td", { class: "num" }, r.orphan_account_count), h("td", { class: "num" }, r.leaver_active_count), h("td", { class: "num" }, r.role_drift_count),
      h("td", { class: "num" }, r.missing_account_count), h("td", { class: "num" }, r.directory_mismatch_count), h("td", { class: "mono" }, r.error || ""))), "No runs yet.")),
  ];
}

async function reportsView() {
  const rules = await api("/api/console/rules");
  const roleNames = [...new Set(rules.map((r) => r.app_role))].sort();
  const role = h("select", { name: "role", "aria-label": "Role" }, roleNames.map((r) => h("option", { value: r }, r)));
  const asOf = h("input", { type: "datetime-local", step: "1", "aria-label": "As of (your local time)" });
  const inactive = h("input", { type: "checkbox" });
  const output = h("div", {});
  const run = button("Show holders", "primary", (b) => act(b, async () => {
    const params = new URLSearchParams({ role: role.value });
    if (asOf.value) params.set("asOf", new Date(asOf.value).toISOString());
    if (inactive.checked) params.set("includeInactive", "true");
    const report = await api(`/api/reports/role-holders?${params}`);
    render(output, report.apps.map((a) => h("div", {},
      h("h3", {}, `${a.app}: `, a.error ? pill(a.error, "bad") : `${a.count} holder(s) as of `, a.error ? null : when(a.as_of)),
      a.error ? null : table(["Account", "Worker", "Name (current HR)", "Dept / job (current HR)", "Active", "Granted"], a.holders.map((x) => h("tr", {},
        h("td", { class: "mono" }, x.userName), h("td", {}, personLink(x.externalId)), h("td", {}, x.person ? x.person.name : h("span", { class: "muted" }, "not from HR")),
        h("td", {}, x.person ? `${x.person.department} / ${x.person.job_code}` : "-"), h("td", {}, x.active ? pill("active", "ok") : pill("inactive", "muted")),
        h("td", {}, when(x.grantedAt)))), "Nobody held this role then."))));
  }));
  return panel("Who held a role, and when", "Answered from each app's own temporal history, so it covers changes made outside the hub too. Leave the time empty for now.",
    h("div", { class: "row", style: "margin-bottom: 12px" },
      h("label", { class: "field" }, "Role", role), h("label", { class: "field" }, "As of (your local time)", asOf),
      h("label", { class: "field" }, h("span", {}, inactive, " include inactive accounts")), run),
    output);
}

async function traceView(correlationId) {
  const t = await api(`/api/console/trace/${encodeURIComponent(correlationId)}`);
  return [
    panel("Trace", "Everything recorded under one correlation ID. Search the hub and app logs for the same ID to see each step's log lines.",
      h("p", { class: "mono" }, t.correlation_id),
      h("ul", { class: "timeline" }, t.timeline.map((e) => h("li", { class: /fail|dead/.test(e.action) ? "bad" : e.action === "provisioned" ? "ok" : "" },
        h("div", {}, h("strong", {}, e.action), " ", h("span", { class: "muted" }, `${e.kind} · ${e.component}`)),
        h("div", { class: "when" }, when(e.at)), jsonDetails("details", e.details))))),
    panel("Operations", null, table(["#", "App", "Action", "Status", "Tries", "Error"], t.operations.map((o) => h("tr", {},
      h("td", { class: "num" }, o.operation_id), h("td", {}, o.app), h("td", {}, o.action || "-"), h("td", {}, status(o.status)),
      h("td", { class: "num" }, o.attempt_count), h("td", { class: "mono" }, o.last_error || ""))), "No operations under this ID.")),
  ];
}

async function configView() {
  const [apps, rules] = await Promise.all([api("/api/console/apps"), api("/api/console/rules")]);
  return [
    panel("Apps", null, table(["App", "Name", "SCIM endpoint", "Active"], apps.map((a) => h("tr", {},
      h("td", {}, a.display_name), h("td", { class: "mono" }, a.name), h("td", { class: "mono" }, a.scim_base_url), h("td", {}, a.is_active ? pill("yes", "ok") : pill("no", "muted")))))),
    panel("Role mapping rules", "A role applies when the department and job match; an empty value matches any.",
      table(["App", "Role", "Department", "Job", "Priority", "Active"], rules.map((r) => h("tr", {},
        h("td", {}, r.app), h("td", {}, pill(r.app_role)), h("td", {}, r.department || h("span", { class: "muted" }, "any")),
        h("td", {}, r.job_code || h("span", { class: "muted" }, "any")), h("td", { class: "num" }, r.priority), h("td", {}, r.is_active ? pill("yes", "ok") : pill("no", "muted")))))),
  ];
}

// --- Routing -------------------------------------------------------------------

const ROUTES = {
  overview: { render: overview, refresh: true },
  people: { render: (arg) => peopleView(arg) },
  person: { render: (arg) => personView(arg), nav: "people" },
  events: { render: eventsView },
  operations: { render: (arg) => operationsView(arg) },
  "dead-letters": { render: deadLettersView },
  ingest: { render: ingestView },
  reconciliation: { render: (arg) => reconciliationView(arg) },
  reports: { render: reportsView },
  trace: { render: (arg) => traceView(arg), nav: "events" },
  config: { render: configView },
};

// Counts navigations, so a slow view that finishes after the user has moved on
// is dropped instead of replacing the newer view.
let navigation = 0;

async function route() {
  clearTimeout(refreshTimer);
  const current = ++navigation;
  const [name, ...rest] = (location.hash.slice(1) || "overview").split("/");
  const entry = ROUTES[name] || ROUTES.overview;
  const arg = rest.length ? decodeURIComponent(rest.join("/")) : undefined;
  for (const a of document.querySelectorAll("#nav a")) {
    a.classList.toggle("active", a.getAttribute("href") === `#${entry.nav || name}`);
  }
  try {
    const content = await entry.render(arg);
    if (current !== navigation) return;
    render(view, content);
  } catch (error) {
    if (current !== navigation) return;
    render(view, panel("Could not load this view", null, h("p", { class: "pill bad" }, error.message),
      h("p", { class: "muted" }, "Is the hub running and can it reach SQL Server? Try pwsh scripts/smoke.ps1.")));
  }
  if (entry.refresh) refreshTimer = setTimeout(route, 10000);
}

function navigate() {
  render(view, h("p", { class: "empty" }, "Loading..."));
  route();
}

window.addEventListener("hashchange", navigate);
navigate();
