# Runbook

How to run, reset and troubleshoot Lifecycle Hub on a developer machine. Azure is paused; its notes are in `docs/azure/`.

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
