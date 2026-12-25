# Lifecycle Hub

When someone joins a company, changes roles or leaves, every system they use has to reflect it: the HR system, the company directory and each business application. When those systems drift apart, people are stuck without access they need, or keep access they should no longer have, and nobody can easily prove what happened.

Lifecycle Hub keeps an HR system of record, Microsoft Entra ID and downstream applications in agreement on who has access to what. It detects drift, fixes it according to policy, and keeps an audit history that answers "who had this access, when, and why."

> **Status:** Phase 1, a complete local version, works end to end on a developer machine, with reconciliation, the audit query and web pages for HR, operators and the app. Azure deployment (Phase 2) is paused and nothing runs in Azure: the project runs locally only for now (ADR 0022). See `docs/plans/`.

## How it works

1. **HR changes are detected** from the HR database and a nightly HR file. Invalid rows are set aside with a reason instead of breaking the whole batch.
2. **Each change becomes an event** (joiner, mover, leaver) on Azure Service Bus.
3. **The hub provisions each application** through SCIM 2.0, a standard API for managing user accounts. Retries are automatic and duplicate messages have no extra effect.
4. **Reconciliation runs on a schedule** and compares every system against what HR says should be true, catching anything the events missed.
5. **Every change is recorded** with database-maintained history and one correlation ID that traces it end to end.

## Built with

Python (Azure Functions) for the hub, C# and ASP.NET Core for the downstream application, Azure SQL Database, Azure Service Bus, Microsoft Entra ID and Microsoft Graph, Bicep for infrastructure, GitHub Actions for CI/CD, and Application Insights for monitoring. Each choice and its reasoning is recorded in `docs/adr/`.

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

**Checks**, from the repository root:

```powershell
ruff check; ruff format --check; mypy; pytest      # Python lint, types and unit tests
dotnet test; dotnet format --verify-no-changes     # C# tests and format
pwsh scripts/test-integration.ps1                  # both against SQL Server (needs the containers)
```

## Documentation

* `docs/architecture.md`: components, data flow and failure handling
* `docs/runbook.md`: running, resetting and troubleshooting
* `docs/demo-script.md`: the demo scenarios step by step
* `docs/plans/`: the phase plans
* `docs/adr/`: architecture decision records
* `docs/glossary.md`: terms explained in plain language
* `docs/ai-workflow.md`: how AI coding assistants are used in this project
* `AGENTS.md`: the project brief and working rules
