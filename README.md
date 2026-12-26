# Lifecycle Hub

Companies struggle to answer three questions: who has access to what, should they still have it, and can we prove it? People change jobs or leave, each application keeps its own list of users, and those lists drift apart.

Lifecycle Hub compares business applications and the company directory with the HR system to see who has access to what. It finds access that is wrong, fixes what policy allows, and keeps a history that answers "who had this access, when, and why." Every person in it is synthetic.

> **Status:** the local version works end to end: automatic joiner, mover and leaver changes, reconciliation, an audit query, and web pages for HR, operators and the app. A Power BI report shows the results. Vendor file reconciliation and access reviews are planned. Nothing runs in the cloud, and the directory is simulated. See `docs/plans/roadmap.md`.

## How it works

1. **HR changes are detected** from the HR database and a nightly HR file. Invalid rows are set aside with a reason instead of breaking the whole batch.
2. **Each change becomes an event** (joiner, mover, leaver) on Azure Service Bus.
3. **The hub provisions each application** through SCIM 2.0, a standard API for managing user accounts. Retries are automatic and duplicate messages have no extra effect.
4. **Reconciliation runs on a schedule** and compares every system against what HR says should be true, catching anything the events missed.
5. **Every change is recorded** with database-maintained history and one correlation ID that traces it end to end.

## The report

![Overview page of the Power BI report: six headline numbers above four monthly charts](docs/images/report-overview.jpg)

Three pages in Power BI answer three questions: is access in good shape, what is wrong and where, and can we prove it. Drill through from a chart to the people, changes and timestamps behind it. The data is a year of simulated history with problems planted in it to find. `docs/metrics.md` defines every number.

## Built with

Python (Azure Functions) for the hub, SQL Server, Power BI, the Azure Service Bus and Storage emulators, SCIM 2.0, and GitHub Actions for checks. The sample business application is C# and ASP.NET Core, and will be replaced with Python (ADR 0024). Bicep templates for an Azure deployment are included but paused (ADR 0022). Each choice and its reasoning is recorded in `docs/adr/`.

## Running it locally

**Prerequisites:** Docker Desktop, PowerShell 7, Python 3.12, the .NET 10 SDK (pinned in `global.json`), Azure Functions Core Tools 4 and the Microsoft ODBC Driver 18 for SQL Server. Everything runs on your machine: SQL Server, Azure Storage and Service Bus run as local emulators in containers, and every person in the data is synthetic.

From the repository root:

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements-dev.txt
pwsh scripts/dev-reset.ps1 -Seed 40     # containers, databases and 40 synthetic workers
pwsh scripts/start-all.ps1              # the app, the hub and the HR simulator
```

Then open:

* **HR simulator** at <http://localhost:7080/>: hire, move and terminate people, or drop a nightly file with bad rows
* **Operator console** at <http://localhost:7071/console/>: watch every change flow through, follow a correlation ID, handle findings and dead letters, and ask who held a role when
* **App admin page** at <http://localhost:5281/admin>: change the app directly, to create drift for reconciliation to find

Run the demo scenarios with `pwsh scripts/run-scenarios.ps1`. `docs/demo-script.md` walks through them by hand, and `docs/runbook.md` covers stopping, resetting and troubleshooting.

To see the report, install [Power BI Desktop](https://www.microsoft.com/power-platform/products/power-bi/desktop) (Windows only), create the history and open the project. `docs/runbook.md` covers the first sign-in.

```powershell
pwsh scripts/demo-history.ps1
start report/LifecycleHub.pbip
```

**Checks**, from the repository root:

```powershell
ruff check; ruff format --check; mypy; pytest      # Python lint, types and unit tests
dotnet test; dotnet format --verify-no-changes     # C# tests and format
pwsh scripts/test-integration.ps1                  # both against SQL Server (needs the containers)
```

## Documentation

* `docs/architecture.md`: components, data flow and failure handling
* `docs/local-tour.md`: a hands-on walkthrough of the local system
* `docs/runbook.md`: running, resetting and troubleshooting
* `docs/demo-script.md`: the demo scenarios step by step
* `docs/metrics.md`: what every number in the report means
* `docs/plans/roadmap.md`: what is released, active and planned
* `docs/adr/`: architecture decision records
* `docs/azure/`: the paused Azure setup and deployment notes
* `docs/glossary.md`: terms explained in plain language
* `docs/ai-workflow.md`: how AI coding assistants are used in this project
* `CHANGELOG.md`: what changed in each release
* `AGENTS.md`: the project brief and working rules
