# Architecture

Lifecycle Hub keeps an HR system of record, a directory and downstream applications in agreement on who has access to what. This page describes the components, how data flows between them, and how failures are handled. The reasons behind each choice are in `docs/adr/`.

## Components

```mermaid
flowchart LR
    hrdb[(HR database)] --> ingest
    file[Nightly HR file<br/>Blob Storage] --> ingest
    ingest[HR ingest] --> topic{{Service Bus topic<br/>lifecycle-events}}
    topic --> prov[App provisioner]
    topic --> dsync[Directory sync]
    topic --> audit[Audit writer]
    prov -- SCIM 2.0 --> app[Downstream App<br/>C#, own database]
    dsync --> dir[(Directory)]
    audit --> hubdb[(Hub database)]
    ingest --> hubdb
    prov --> hubdb
    recon[Reconciliation] -- reads --> hrdb
    recon -- SCIM GET --> app
    recon -- reads --> dir
    recon --> hubdb
    hubdb -- reporting views --> pbi[Power BI report]
```

| Component | Code | Responsibility |
| --- | --- | --- |
| HR ingest | `hub/lifecycle/ingest.py` | Reads the full HR snapshot (database every 30 s, or a nightly file), validates each row, quarantines bad rows, compares with what the hub knew, and records joiner, mover, leaver and rehire events |
| Publisher | `hub/lifecycle/publisher.py` | Publishes recorded events to the `lifecycle-events` topic (outbox pattern) |
| App provisioner | `hub/lifecycle/provisioner.py` | Turns each event into SCIM calls against each app, using the role mapping rules |
| Directory sync | `hub/lifecycle/directory_sync.py` | Links each person to their directory account (read only, open decision 8) |
| Audit writer | `hub/lifecycle/audit_writer.py` | Records every event in the hub's audit trail |
| Reconciliation | `hub/lifecycle/reconciler.py` | Compares HR, every app and the directory against the desired state, records findings and fixes what policy allows |
| Pure logic | `hub/core/` | Role mapping, change detection, validation, provisioning plans and comparison, with no I/O |
| Downstream App | `app/` | A C# app with its own users and roles, provisioned through its SCIM 2.0 endpoint, with temporal history for the audit query |
| Operator console | `hub/console/`, `hub/lifecycle/console_queries.py` | Read-only views of the hub plus the audited operator actions |
| Reporting views | `db/hub/V004__reporting_views.sql` | Presents the hub's tables as facts and dimensions, readable by a login that can see nothing else |
| Power BI report | `report/` | The data model, measures and three pages, stored as text files |
| Simulated history | `tools/history/` | Generates a repeatable year of history for the report, in its own database |
| HR simulator | `tools/hrsim/` | The simulated HR system: synthetic population, HR actions, nightly file, fake directory, and its web page |
| Scenarios | `tools/scenarios/` | The demo scenarios as runnable end-to-end checks |

Each system owns its own database (ADR 0003): `hr` for HR, `hub` for the hub and `app` for the Downstream App. The hub reads the app only through SCIM and its audit API, never its database.

## Data flow for one change

1. HR changes a worker. Each change raises the worker's `version`.
2. HR ingest takes the `hr-ingest` lock, reads every worker and validates each row. Invalid rows go to `hr_ingest_rejection` with a reason; the rest continue (ADR 0008).
3. For each worker whose version or relevant fields changed, ingest updates `person` and records a `lifecycle_event` with the idempotency key `<worker>:<event type>:v<version>` and a new correlation ID, in one transaction (ADR 0006, ADR 0007).
4. Unpublished events are sent to the topic and marked published. A crash in between leaves them unpublished, so the next run sends them: at least once, never lost.
5. Each subscriber receives its own copy:
   * The **provisioner** takes the person's lock, creates one `provisioning_operation` per event and app, computes the desired account from the rules, reads the account through SCIM, and applies only the difference.
   * The **audit writer** records the event once.
   * **Directory sync** links the person to their directory account.
6. Every log line, SCIM request (`X-Correlation-ID`) and audit row carries the correlation ID.

## Guarantees and how they are kept

**Duplicates have no extra effect.** An event and app share one operation (a unique key). If it already succeeded, a redelivery is recorded as `duplicate_skipped` and does nothing. The audit writer ignores a second copy of the same entry.

**Per-person order.** Each operation records the HR version it applied. An event older than the last applied version for that person and app is `skipped` as stale, so a late joiner cannot undo a leaver (ADR 0006). Reconciliation fixes record the version too.

**Failures are visible.** SCIM errors are classified:

* *Transient*: no connection, a timeout, 408, 429, 500, 502, 503, 504 or a reply that is not SCIM. Also 401 and 403, which mean the hub's credentials or the app's hosting are wrong rather than the change, and a 404 from the Users collection, which means the hub is talking to the wrong URL. These are retried 1, 2, 4 and 8 seconds apart within a delivery, then the message is abandoned and Service Bus redelivers it. After 10 deliveries it moves to the dead-letter queue, and the operation becomes `dead_lettered`.
* *Permanent*: any other error status, such as 400 for invalid data or a 404 for one user that no longer exists. The operation becomes `failed` with the app's error, and the message completes.
* *Conflict* (409, for example a userName taken by another account): treated as permanent and recorded for a person to look at.

Failed and dead-lettered operations, quarantined rows and dead-lettered messages all appear on the operator console. An operator can resend once the cause is fixed. The runbook lists the retry windows.

**One bad record never blocks the batch.** Validation is per row, and a nightly file that is not text at all fails only that batch.

**Concurrency.** Ingest and reconciliation take application locks (`sp_getapplock`) so only one runs at a time. Provisioning and reconciliation fixes for the same person serialize on a per-person lock. Both databases use read-committed snapshot isolation, and deadlocks are retried.

## Reconciliation

Events can be missed: a change made in the app directly, a message lost, or a bug. Reconciliation is the safety net, run every 15 minutes and on demand. It reads actual state from every system rather than trusting the hub's own records:

| Finding | Meaning | Policy (ADR 0013) |
| --- | --- | --- |
| `role_drift` | An active person's roles differ from what the rules map | Fixed automatically |
| `leaver_active` | A terminated person still has an active account | Fixed automatically (deactivated) |
| `orphan_account` | An app account with no matching HR worker | Reported |
| `missing_account` | An active HR worker with no app account | Reported |
| `directory_mismatch` | Directory and HR disagree | Reported (open decision 8) |

A finding is updated on each run while the difference remains, closed when it is no longer seen, and keeps an operator's *accepted* decision.

## Audit history

The `person`, `role_mapping_rule` and app `users` and `user_roles` tables are system-versioned temporal tables (ADR 0004). "Who had role X in app Y at time Z" is answered by the app's own `FOR SYSTEM_TIME AS OF` query, so it covers changes made outside the hub too. The hub joins HR details to each holder.

## Reporting

The report reads only the views in the hub's `reporting` schema (ADR 0027). They form a star schema: *fact* views record what happened (findings, runs, operations, HR changes, roles held) and *dimension* views hold what to group by (date, app, person). One filter on a dimension reaches every fact.

Views rename, join and classify. Totals and averages are measures in the report, so they respond to filters. `docs/metrics.md` defines each one.

The report normally reads `hub_demo`, which holds simulated history and which the hub never touches (ADR 0025). The same views exist in the working `hub` database.

## Local and Azure

The design is one codebase for both, switched by configuration (Section 14 of AGENTS.md), but the code Azure needs is not all built (ADR 0022). The stand-ins used locally:

| Azure | Local |
| --- | --- |
| Azure SQL Database | SQL Server 2022 container |
| Service Bus (Standard) | Service Bus emulator |
| Blob Storage | Azurite |
| Function App | Azure Functions Core Tools |
| Microsoft Entra ID and Graph | A fake directory file (`tools/hrsim/directory.py`) |
| Entra token between hub and app | A development-only bearer token (ADR 0011) |

Azure is paused (ADR 0022). Behavior that only the emulators have shown must be confirmed there if it resumes.
