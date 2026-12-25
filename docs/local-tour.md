# A guided tour of Lifecycle Hub, running locally

This page is a hands-on tour of everything Phase 1 built. Read it top to bottom once: it explains what each piece does, why it exists, and gives you something to try at each step so you can watch it happen. `docs/architecture.md` is the reference; this page is the walkthrough.

## 1. The problem in one paragraph

A company has three kinds of systems that must agree about people: **HR** (who works here, in which department, doing which job), the **directory** (Entra ID: who can sign in) and **business apps** (who has which role inside each app). People join, move and leave. If the systems drift apart, someone keeps access they should have lost or lacks access they need, and nobody can prove what happened. Lifecycle Hub sits in the middle: it watches HR, tells the apps what to change, double-checks everyone on a schedule, and keeps a history of every change.

## 2. The five running pieces

```mermaid
flowchart LR
    hrsim[HR simulator<br/>:7080] -- writes --> hrdb[(hr database)]
    hrdb -- "read every 30 s" --> ingest
    subgraph hub [Hub: Python Azure Functions, :7071]
      ingest[HR ingest] --> topic{{Service Bus topic<br/>lifecycle-events}}
      topic --> prov[App provisioner]
      topic --> audit[Audit writer]
      topic --> dsync[Directory sync]
      recon[Reconciliation<br/>every 15 min]
      console[Operator console]
    end
    prov -- "SCIM 2.0 over HTTP" --> app[Downstream App<br/>C#, :5281]
    app --> appdb[(app database)]
    audit --> hubdb[(hub database)]
    recon -- "SCIM GET" --> app
    recon -- reads --> hrdb
```

| Piece | Where | Plays the part of | Local stand-in for Azure |
| --- | --- | --- | --- |
| **HR simulator** | `tools/hrsim/`, <http://localhost:7080/> | The company's HR system | Runs as a small Python web server |
| **Hub** | `hub/`, <http://localhost:7071/console/> | The integration engine | Azure Functions Core Tools (`func start`) instead of a Function App |
| **Downstream App** | `app/`, <http://localhost:5281/admin> | A business app with its own users and roles | `dotnet run` instead of App Service |
| **Containers** | `compose.yaml` | Azure SQL, Service Bus, Blob Storage | SQL Server 2022, the Service Bus emulator, Azurite |
| **Fake directory** | `.local/fake-directory.json` | Entra ID | A JSON file (Graph can't run locally) |

Three separate databases (`hr`, `hub`, `app`) live in the one SQL Server container. Each system owns its own (ADR 0003), and the hub never reads the app's database: it only talks to the app through SCIM, the same way it would talk to a real SaaS product.

**Language split:** the hub is Python because it is mostly glue and logic; the app is C# because it represents "someone else's system". Python replaces it in `v0.3.0` (ADR 0024). They share nothing but the SCIM HTTP contract (ADR 0001), so either side could be replaced.

## 3. Starting and stopping

Docker Desktop must be running first. Then, from the repository root:

```powershell
pwsh scripts/dev-reset.ps1 -Seed 40
```

```powershell
pwsh scripts/start-all.ps1
```

What these do:

* `dev-reset.ps1` throws away the containers, starts fresh ones (`dev-up.ps1`), applies the SQL scripts in `db/` in version order (`V001`, `V002`, ...), then asks the HR simulator to invent 40 synthetic workers.
* `start-all.ps1` starts the app, the hub and the HR simulator in the background, logging to `.local/app.log`, `.local/hub.log` and `.local/hrsim.log`.
* Within about 30 seconds the hub's timer reads HR, sees 40 workers it has never seen, records 40 **joiner** events, and the provisioner creates their accounts in the app.

Check the plumbing at any time:

```powershell
pwsh scripts/smoke.ps1
```

It writes to and reads from SQL Server, Blob Storage and Service Bus, and prints `[ OK ]` for each.

Stop with `pwsh scripts/stop-all.ps1` (the three processes) and `pwsh scripts/dev-down.ps1` (the containers). Nothing in the containers is kept on disk, so the next start is always clean.

## 4. Follow one change through the system

This is the most useful thing to do first. Open the three pages side by side:

* **HR**: <http://localhost:7080/>
* **Console**: <http://localhost:7071/console/>
* **App admin**: <http://localhost:5281/admin>

Then hire someone in HR and watch what happens, step by step.

**Step 1: HR changes a row.** The simulator inserts a row in `hr.dbo.worker` with `version = 1`. Every later change to that worker raises `version`. This version number is how the hub keeps events in order later.

**Step 2: Ingest notices** (`hub/lifecycle/ingest.py`, pure logic in `hub/core/change_detection.py`). Every 30 seconds the hub reads *every* HR row and compares it with what it already knows in `hub.dbo.person` (a "snapshot diff", ADR 0008). Each row is validated first; a bad row is set aside in `hr_ingest_rejection` with a reason, and the rest carry on. A new worker becomes a `joiner` event. Don't want to wait? Press **Run ingest now** on the console.

**Step 3: The event is recorded, then published** (`publisher.py`). The event row is saved with an **idempotency key** like `W000041:joiner:v1` (unique in the database, so the same change can never be recorded twice) and a fresh **correlation ID**. Only after it is saved is it sent to the Service Bus topic. If the hub crashed between the two, the next run would send it: the "outbox" pattern, meaning events are delivered at least once and never lost.

**Step 4: Three subscribers each get a copy.** A topic is like a mailing list: `app-provisioner`, `audit-writer` and `directory-sync` each have their own subscription, their own retries and their own dead-letter queue, so a slow app never holds up the audit trail.

**Step 5: The provisioner works out the desired roles** (`hub/core/roles.py`). The rules live in `hub.dbo.role_mapping_rule` (see the console's *Rules* tab). For example, everyone gets `app.user`; `SAL` (Sales) also gets `crm.user` and `reports.viewer`; managers (`MGR1`) also get `approvals.manager`. A person holds the union of every matching rule.

**Step 6: It calls the app through SCIM** (`hub/lifecycle/scim_client.py` to `app/Scim/ScimEndpoints.cs`). It first asks the app "do you have a user with this userName?", then sends only the difference: a `POST /Users` for a new person, a `PATCH` for a role change or deactivation. Every request carries the `X-Correlation-ID` header.

**Step 7: Everything is written down.** `provisioning_operation` records the attempt and its result, `audit_entry` records the event, and the app's own `users` and `user_roles` tables are **temporal**: SQL Server keeps every past version of each row automatically, with the time range it was valid.

**See it all:** on the console, open the person, then click the event's correlation ID (*Trace* column). That page lists every database record under that one ID. Then search the logs for the same ID from both sides:

```powershell
Select-String -Path .local/hub.log, .local/app.log -Pattern '<paste the correlation id>'
```

## 5. The nine scenarios: what each one proves

These are the acceptance tests from `AGENTS.md` Section 12. `docs/demo-script.md` has the clicks for each; here is *why* each one matters and which code is responsible.

| # | Scenario | Try it | What it proves | Where the logic lives |
| --- | --- | --- | --- | --- |
| 1 | **Joiner** | Hire someone in HR | A new worker gets an account with the mapped roles within seconds | `ingest.py`, `provisioner.py`, `core/roles.py` |
| 2 | **Mover** | Transfer a worker to a new department | Old roles are removed and new ones granted, new ones *first*, in one SCIM PATCH, so there's no moment with no access (ADR 0012) | `core/provisioning.py` |
| 3 | **Leaver** | Terminate a worker | The account is deactivated immediately but keeps its roles, for the record (ADR 0012) | `core/provisioning.py` |
| 4 | **App down** | `pwsh scripts/stop-app.ps1`, terminate someone, then `pwsh scripts/start-app.ps1 -Background` within ~2 min | Failures are retried with backoff (1, 2, 4, 8 s, then redelivery) and there is exactly one operation, never a duplicate. Wait too long and the message lands on *Dead letters*, where you press **Resend** | `provisioner.py` error classification |
| 5 | **Duplicate** | Console *Events*: **Send again** on a succeeded event | Delivering the same event twice has one effect: the audit shows `duplicate_skipped` | unique key on (event, app) in `provisioning_operation` |
| 6 | **Bad row** | HR *Drop a nightly file* with bad rows ticked | Bad rows are quarantined with a reason; good rows in the same file still go through | `core/validation.py`, blob trigger in `function_app.py` |
| 7 | **Drift** | App admin: grant `tickets.admin` to someone, then console *Reconciliation* → **Run now** | Changes made behind the hub's back are found and, for role drift, undone automatically (ADR 0013) | `reconciler.py`, `core/reconciliation.py` |
| 8 | **Orphan** | App admin: create `contractor@example.test`, run reconciliation | An account with no HR record is *reported*, never deleted automatically; an operator can **Accept** it with a note | same |
| 9 | **Audit query** | Note the time, transfer someone out of Sales, then console *Reports* for `crm.user` as of that time | "Who had role X at time Z" is answered from the app's temporal history, so it covers changes made outside the hub too | `app/Audit/AuditEndpoints.cs`, `app_audit.py` |

Run all nine automatically (each prints PASS or FAIL with what it saw):

```powershell
pwsh scripts/run-scenarios.ps1
```

Or a few by name:

```powershell
pwsh scripts/run-scenarios.ps1 -Scenario joiner, drift
```

## 6. Poke the APIs directly

The pages are convenient, but calling the APIs yourself is the best way to understand the contract. All of these work in PowerShell 7.

**The hub's health and the role report:**

```powershell
Invoke-RestMethod http://localhost:7071/api/health
```

```powershell
Invoke-RestMethod "http://localhost:7071/api/reports/role-holders?role=crm.user" | ConvertTo-Json -Depth 6
```

**Trigger work now instead of waiting for a timer** (POSTs need a JSON content type, so other websites in your browser can't call them):

```powershell
Invoke-RestMethod -Method Post -ContentType 'application/json' -Body '{}' http://localhost:7071/api/ingest/run
```

```powershell
Invoke-RestMethod -Method Post -ContentType 'application/json' -Body '{}' http://localhost:7071/api/reconciliation/run
```

**Talk SCIM to the app as the hub does.** Locally the hub uses a development-only bearer token from `.env` (ADR 0011); the app refuses to run that way outside Development. This loads the token into a variable without printing it:

```powershell
$token = ((Get-Content .env | Where-Object { $_ -like 'SCIM_DEV_TOKEN=*' }) -split '=', 2)[1]
```

```powershell
Invoke-RestMethod -Headers @{ Authorization = "Bearer $token" } "http://localhost:5281/scim/v2/Users?count=2" | ConvertTo-Json -Depth 6
```

```powershell
Invoke-RestMethod -Headers @{ Authorization = "Bearer $token" } 'http://localhost:5281/scim/v2/Users?filter=userName eq "arden.calder@example.test"' | ConvertTo-Json -Depth 6
```

Notice the shape: `externalId` is the HR worker ID, `roles` is a list, and `active` is how a leaver is represented. Now try it without the header: you get a `401` in SCIM's error format. In Phase 2 that same check is done with an Entra ID token instead of the dev token (ADR 0005, 0017).

(The user name above is from one seeded run; the population is random, so pick one from the first query.)

## 7. Read the code in this order

1. `hub/core/` — pure logic with no I/O. Start with `roles.py`, `idempotency.py`, `change_detection.py`, then `provisioning.py` and `reconciliation.py`. Small, fully unit-tested, and the heart of the system.
2. `hub/function_app.py` — every trigger (timer, blob, Service Bus, HTTP) as a thin adapter that calls a service in `hub/lifecycle/`.
3. `hub/lifecycle/ingest.py`, `provisioner.py`, `reconciler.py` — the services that do I/O around the core logic.
4. `app/Program.cs`, then `app/Scim/ScimEndpoints.cs` — the C# side: dependency injection, EF Core, minimal APIs.
5. `db/*/V*.sql` — the schemas, including the temporal tables.

Tests are a good second view of the same code:

```powershell
pytest
```

```powershell
dotnet test
```

```powershell
pwsh scripts/test-integration.ps1
```

The first two need nothing running. The third runs against the SQL Server container, in separate `*_test` databases, so it never touches your demo data.

## 8. What changes in Azure (Phase 2)

Phase 2 is paused and nothing is deployed (ADR 0022); this describes what applies when it resumes.

The code stays the same; only configuration and hosting change (AGENTS.md Section 14).

| Local today | Azure in Phase 2 | What has to change |
| --- | --- | --- |
| SQL Server container, `sa` password | Azure SQL, Entra-only sign-in | Connection strings use managed identity, no passwords |
| Service Bus emulator, connection string | Service Bus Standard | Managed identity instead of a shared key |
| Azurite | Storage account | Managed identity; nightly file via Event Grid |
| `func start` | Function App on Flex Consumption (ADR 0015) | Hosting only |
| `dotnet run` | App Service, Linux Basic (ADR 0014) | Hosting only |
| Dev bearer token (the `TODO(owner)` in `function_app.py`) | Entra token with the `Scim.Provision` role (ADR 0016, 0017) | The one real code change: token issuing in the hub, validation in the app |
| Fake directory JSON | Still the fake directory | Graph arrives in Phase 3 |
| HR simulator on your machine | Still on your machine, pointed at Azure's `hr` database (ADR 0019) | Configuration |

Things the local stack cannot prove, flagged in the architecture doc: emulator behavior (Service Bus, Azurite) must be confirmed in Azure, and timings on Windows (for example the ~2 s refused-connection delay in the app-down scenario) differ from Linux.

## 9. When something looks wrong

* **Logs:** `.local/hub.log`, `.local/app.log`, `.local/hrsim.log`, each with an `.err.log`.
* **Nothing happens after a restart:** the timers wait up to a minute for an old lease to expire. Press **Run ingest now**.
* **Published column says "waiting":** Service Bus isn't reachable; run `pwsh scripts/smoke.ps1`.
* **An operation stays pending:** the app is down or erroring; the attempt count and error are on the person's page.

`docs/runbook.md` has the full troubleshooting list.
