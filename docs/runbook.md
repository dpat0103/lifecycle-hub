# Runbook

How to run, reset and troubleshoot Lifecycle Hub on a developer machine, and how to deploy it to Azure (see [Azure](#azure)).

## Prerequisites

* Windows, macOS or Linux with **Docker Desktop** (or Docker Engine with Compose)
* **PowerShell 7** (`pwsh`)
* **Python 3.12**
* **.NET 10 SDK** (pinned in `global.json`)
* **Azure Functions Core Tools 4** (`func`)
* **Microsoft ODBC Driver 18 for SQL Server**
* **Power BI Desktop**, for the report only (Windows only)

One-time setup, from the repository root:

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1          # Linux/macOS: . .venv/bin/activate
python -m pip install -r requirements-dev.txt
```

## Start, stop and reset

| Task | Command |
| --- | --- |
| Start the containers and apply database migrations | `pwsh scripts/dev-up.ps1` |
| Start from scratch with 40 synthetic workers | `pwsh scripts/dev-reset.ps1 -Seed 40` |
| Start the app, the hub and the HR simulator | `pwsh scripts/start-all.ps1` |
| Stop the app, the hub and the HR simulator | `pwsh scripts/stop-all.ps1` |
| Stop the containers (deletes all local data) | `pwsh scripts/dev-down.ps1` |
| Check SQL Server, Blob Storage and Service Bus | `pwsh scripts/smoke.ps1` |

`dev-up` copies `.env.example` to `.env` the first time. `.env` holds local-only values; never put real credentials in it.

Each component can also run on its own, in the foreground, which is handy for watching its log: `start-app.ps1`, `start-hub.ps1` and `start-hrsim.ps1`. With `-Background` they log to `.local/<name>.log`, and the matching `stop-*.ps1` stops them.

`dev-reset` deletes the containers' volumes, so it erases every database. Stop the components first (`stop-all.ps1`) so no log file in `.local/` is locked.

## Pages and endpoints

| Page | URL | What it is for |
| --- | --- | --- |
| HR simulator | <http://localhost:7080/> | Act as HR: hire, transfer, leave of absence, terminate, rehire, drop a nightly file with bad rows, enable or disable fake directory accounts |
| Operator console | <http://localhost:7071/console/> | Watch and operate the hub: overview and app health, people, events, operations, dead letters, ingest batches and quarantined rows, reconciliation findings, the role-holders report and correlation traces |
| App admin page | <http://localhost:5281/admin> | Act as the app's own administrator. Changes here bypass the hub, so they create drift for reconciliation to find. Development only |

The hub's operator endpoints. Every one that changes something records an audit entry, and every POST needs `Content-Type: application/json`, so that other websites open in your browser cannot call them:

* `POST /api/ingest/run`: read HR now instead of waiting for the timer
* `POST /api/reconciliation/run`: reconcile now (409 if a run is already going)
* `POST /api/events/{id}/redeliver[?retry_failed=true]`: publish a recorded event again
* `POST /api/dead-letters/{subscription}/{message_id}/resend`: resend a dead-lettered event
* `POST /api/findings/{id}/accept` or `/resolve` with `{"note": "..."}`: close a finding by hand
* `GET /api/reports/role-holders?role=X[&asOf=ISO time][&includeInactive=true]`: who held a role, and when

## Schedules

The hub reads the HR database every 30 seconds and reconciles every 15 minutes. Change them with `HR_INGEST_SCHEDULE` and `RECONCILIATION_SCHEDULE` in `.env` (NCRONTAB with seconds). A nightly file dropped into the `hr-drop` container is picked up by the blob trigger within about a minute.

## Demo scenarios

```powershell
pwsh scripts/run-scenarios.ps1                       # all nine against the running system
pwsh scripts/run-scenarios.ps1 -Scenario joiner, drift
pwsh scripts/run-scenarios.ps1 -Reset                # fresh stack and population first
```

Each scenario prints PASS or FAIL with what it saw. The script exits non-zero if any failed. `docs/demo-script.md` walks through them by hand in the web pages.

## Report

```powershell
pwsh scripts/demo-history.ps1                      # a year of simulated history, ending yesterday
pwsh scripts/demo-history.ps1 --end 2026-12-24     # the same rows every time
start report/LifecycleHub.pbip
```

The history goes into its own database, `hub_demo`, and each run replaces it. The running system is not touched. `--seed`, `--days` and `--people` change the history. After `dev-down` or `dev-reset`, which delete all local data, run the command again.

The first time, in Power BI Desktop:

1. Press **Refresh now** in the yellow bar, or **Refresh** on the Home tab.
2. In the sign-in window choose **Database** on the left, *not* Windows. The user name is `lifecyclehub_report`, and the password is `REPORTING_SQL_PASSWORD` in `.env`, or in `.env.example` if your `.env` is older than that setting.
3. If it warns that the connection is not encrypted, press **OK**. The database is on your own machine.

Power BI remembers the sign-in outside the repository. To report on the working system instead, use **Transform data > Edit parameters**, change `Database` to `hub`, and do not commit that change.

`docs/metrics.md` defines every number and has SQL to check them. Power BI may rewrite files under `report/` when you save, so read the diff before committing.

## Tests

| Tests | Command | Needs |
| --- | --- | --- |
| Python unit tests, lint and types | `pytest`, `ruff check`, `ruff format --check`, `mypy` | nothing |
| C# tests and format | `dotnet test`, `dotnet format --verify-no-changes` | nothing (SQL tests skip) |
| Integration tests (Python and C# against SQL Server) | `pwsh scripts/test-integration.ps1` | the containers |
| End-to-end scenarios as pytest | `pytest -m e2e tools/scenarios` | everything running |

Integration tests use their own `*_test` databases, so they never touch the data you are demoing with.

## Troubleshooting

**Where are the logs?** `.local/app.log`, `.local/hub.log` and `.local/hrsim.log` (with `.err.log` beside each). Every hub log line about an event carries its correlation ID, and the app logs the same ID from the `X-Correlation-ID` header. The console's trace view (`#trace/<id>`) shows every database record under one ID.

**An event did not reach the app.** Open the person in the console. The events table shows each event's operations:

* *pending* with an error and a growing attempt count means the hub is retrying. When the app refuses connections, a message is retried for 10 deliveries, each with retries 1, 2, 4 and 8 seconds apart: about 2.5 minutes in principle, but about 6 minutes on Windows, where each refused connection to localhost takes about 2 seconds to fail. When the app accepts connections but hangs, each attempt waits for the 10-second timeout, which stretches the window to about 11 minutes.
* *dead_lettered* means every delivery failed. Fix the cause, then press **Resend** on the console's Dead letters page, or **Retry failed** on the event.
* *failed* means the app gave a permanent error, such as a 400 for invalid data. Read the error, fix the data or the rule, then **Retry failed**.

**The console shows "waiting" in the Published column.** The event was recorded but not yet published to Service Bus. The next ingest run publishes it. Check that the Service Bus emulator is running (`pwsh scripts/smoke.ps1`).

**The hub starts but nothing happens.** After a restart, the timers wait for the previous host's lease in Azurite to expire, which can take up to a minute. Use `POST /api/ingest/run` or the console's **Run ingest now** button meanwhile.

**The hub fails with "No module named pyodbc".** The Functions host started the wrong Python. `start-hub.ps1` points it at `.venv`. Run the hub through that script, not plain `func start`.

**`dotnet test` fails because a DLL is locked.** An older copy of the app is running from `bin`. `start-app.ps1` runs the app from `.local/app-run`, so stop that stray process and use the script.

**Power BI says the login failed.** Run `pwsh scripts/dev-up.ps1`, which creates the login, then `pwsh scripts/demo-history.ps1`. If Power BI saved a wrong password, clear it under **File > Options and settings > Data source settings**.

**A reconciliation finding should stay open.** Accept it with a note (`accepted`). Later runs keep it accepted while the difference remains. **Resolved** (`manually_resolved`) records that it was fixed outside the hub.

## Azure

**Paused:** nothing is deployed and the project runs locally only (ADR 0022). This section is kept for when Phase 2 resumes.

Phase 2 is being built in steps, so this section grows with each task. The owner runs every command here; AI assistants never create, change or delete Azure resources (`CLAUDE.md`). One-time setup of the subscription and tools is in `docs/azure-setup-checklist.md`.

### Deploy the infrastructure

`infra/main.bicep` describes every resource, and `infra/params/dev.bicepparam` holds the dev values.

Deploy as the `deployer@<tenant domain>` work account from `docs/azure-setup-checklist.md`, step 8, not your personal Microsoft account: the deployment creates the Downstream App's app registration, which personal accounts can't deploy (ADR 0016). Check with `az account show --query user.name`. Three values that belong to your tenant and machine are read from environment variables, so they never enter the repository. Set them in the PowerShell window you deploy from. They last only as long as that window, so set them again in a new one:

```powershell
$env:LIFECYCLEHUB_SQL_ADMIN_GROUP_ID = az ad group show --group sqladmins-lifecyclehub-dev --query id --output tsv
$env:LIFECYCLEHUB_OWNER_IP = Invoke-RestMethod https://api.ipify.org   # your public IPv4 address, for the SQL firewall; any "what is my IP" service works
$env:LIFECYCLEHUB_BUDGET_EMAIL = '<address for budget alerts>'
```

Create the empty resource group once, check and preview the change, then deploy. `validate` runs Azure's pre-deployment checks, including App Service quota, and creates nothing:

```powershell
az group create --name rg-lifecyclehub-dev --location centralus
az deployment group validate --resource-group rg-lifecyclehub-dev --parameters infra/params/dev.bicepparam --query properties.provisioningState
az deployment group what-if --resource-group rg-lifecyclehub-dev --parameters infra/params/dev.bicepparam
az deployment group create --resource-group rg-lifecyclehub-dev --parameters infra/params/dev.bicepparam --name lifecyclehub-dev
```

Running the deployment again is safe: it changes only what differs from the templates. The first dev deployment, on 2026-12-14, was named `t2-initial`; use `lifecyclehub-dev` from now on, and read outputs from whichever name you deployed with.

What-if on a deployed environment lists some `Modify` and `Unsupported` entries that aren't real changes: properties Azure fills with defaults (Service Bus and storage settings, extra diagnostic log categories that stay disabled), site settings the preview can't read back, the budget's start date expression, and role assignments whose names depend on the hub's identity. Treat `Create` or `Delete` of a whole resource, or a change to a value the templates set, as real.

What-if doesn't preview the Microsoft Graph resources (the app registration, its service principal and the hub's two role grants); Azure doesn't support what-if for them. They are checked only when the deployment runs. If the deployment fails on `hubScimProvision` or `hubAuditRead`:

* **Principal not found (first deployment):** the hub's new managed identity hasn't reached Microsoft Graph yet. Wait a minute and run the deployment again.
* **Permissions error:** the deployer's Entra role isn't enough to grant app roles. Stop and record the error before choosing a broader role.

The deployment's outputs hold the names, URLs and client ID that later steps need:

```powershell
az deployment group show --resource-group rg-lifecyclehub-dev --name lifecyclehub-dev --query properties.outputs
```

Neither the hub's nor the app's code is deployed yet, and neither can start in Azure until its Phase 2 task lands, so a stopped or restarting site is expected, not a deployment fault:

* the hub until T5: its settings use managed identity, which the code doesn't read yet
* the Downstream App until T6: it runs as Production, where the development token is refused and Entra token validation doesn't exist yet, so it stops at startup

When your public IP address changes, set `LIFECYCLEHUB_OWNER_IP` again and rerun the deployment; it updates the `AllowOwner` SQL firewall rule in place. Deploying with the variable unset leaves an existing rule as it is, because deployments only add and change, never remove.

The `budgetStartDate` parameter defaults to the first of the current month, because the budget API rejects a start date in an earlier month on a new budget.

If a deployment reports that a storage, SQL or Service Bus name is taken, set `globalNameSuffix` in the parameter file to a few lowercase letters or digits.

### Tear down

```powershell
az group delete --name rg-lifecyclehub-dev
```

This deletes everything in the resource group, including the data in the three databases. A deployment recreates it all.

The app registration `lifecyclehub-app-dev` lives in the tenant, not the resource group, so deleting the group leaves it. It costs nothing, and the next deployment reuses it and grants its roles to the new hub identity.

On 2026-12-21 the environment was torn down for good (ADR 0022): the resource group was deleted, then the registration with `az ad app delete --id <appId>` (the delete by `uniqueName` through Graph was not tried). Entra keeps a deleted registration in its deleted items for 30 days, so a deployment before about 2027-01-20 may collide with it: wait, permanently delete it from deleted items, or change its name. The budget can stay listed after its resource group is gone; `az consumption budget delete --budget-name budget-lifecyclehub-dev --resource-group rg-lifecyclehub-dev` removed it.

### What costs money while idle

| Resource | Idle cost |
| --- | --- |
| App Service plan, Basic B1 | A fixed hourly charge while the plan exists, whether or not the app runs (about $12 a month in West US 2, where it runs because Central US has no App Service quota, ADR 0021). The largest idle cost. With `appServiceSku = 'F1'` it's free, but the app sleeps after 20 idle minutes and stops with HTTP 403 until midnight UTC after 60 CPU minutes in a day (ADR 0021) |
| Service Bus Standard namespace | A fixed monthly base charge, covered for 12 months by the pay-as-you-go free services (750 base-unit hours a month) |
| Function app, Flex Consumption | Nothing while idle (no always-ready instances); executions draw on a monthly free grant |
| SQL databases `hr`, `hub`, `app` | Nothing within the free offer. Each database pauses after 15 minutes without activity, and pauses until next month if its monthly allowance runs out, instead of billing. The hub's timers run once a day for this reason (ADR 0020); during a demo, start ingest and reconciliation on demand |
| Log Analytics and Application Insights | Pay per GB ingested; capped at 1 GB a day |
| Storage account | Pennies |
| Resource group budget | Free; sends alerts at 50%, 80% and 100% of actual cost and 100% of forecast |

Check current prices in the Azure pricing calculator for your region. Deleting the resource group between work sessions brings the cost to zero.
