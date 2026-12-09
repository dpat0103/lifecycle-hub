# Lifecycle Hub

When someone joins a company, changes roles or leaves, every system they use has to reflect it: the HR system, the company directory and each business application. When those systems drift apart, people are stuck without access they need, or keep access they should no longer have, and nobody can easily prove what happened.

Lifecycle Hub keeps an HR system of record, Microsoft Entra ID and downstream applications in agreement on who has access to what. It detects drift, fixes it according to policy, and keeps an audit history that answers "who had this access, when, and why."

> **Status:** in development. Phase 1, a working local version, is in progress. See `docs/plans/`.

## How it works

1. **HR changes are detected** from the HR database and a nightly HR file. Invalid rows are set aside with a reason instead of breaking the whole batch.
2. **Each change becomes an event** (joiner, mover, leaver) on Azure Service Bus.
3. **The hub provisions each application** through SCIM 2.0, a standard API for managing user accounts. Retries are automatic and duplicate messages have no extra effect.
4. **Reconciliation runs on a schedule** and compares every system against what HR says should be true, catching anything the events missed.
5. **Every change is recorded** with database-maintained history and one correlation ID that traces it end to end.

## Built with

Python (Azure Functions) for the hub, C# and ASP.NET Core for the downstream application, Azure SQL Database, Azure Service Bus, Microsoft Entra ID and Microsoft Graph, Bicep for infrastructure, GitHub Actions for CI/CD, and Application Insights for monitoring. Each choice and its reasoning is recorded in `docs/adr/`.

## Running it locally

Full setup instructions will be added as Phase 1 progresses. What works today:

**Prerequisites:** Python 3.12, the .NET 10 SDK (pinned in `global.json`), PowerShell 7 and Git.

**Python hub checks**, from the repository root:

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements-dev.txt
ruff check
ruff format --check
mypy
pytest
```

Until the first Python tests arrive (Phase 1, task T6), `pytest` reports that no tests were collected and exits with code 5. That is expected.

**C# app checks**, from the repository root:

```powershell
dotnet build
dotnet test
dotnet format --verify-no-changes
```

## Documentation

* `docs/plans/`: the phase plans
* `docs/adr/`: architecture decision records
* `docs/glossary.md`: terms explained in plain language
* `docs/ai-workflow.md`: how AI coding assistants are used in this project
* `AGENTS.md`: the project brief and working rules
