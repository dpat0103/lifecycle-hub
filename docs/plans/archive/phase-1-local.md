# Phase 1 Plan: Local MVP

> **Archived.** A record of the original plan, not current work. See `docs/plans/roadmap.md`.

Read `AGENTS.md` first. Everything there applies here, especially Section 2 (how we work together) and Section 9 (open decisions). This file covers only the current phase.

## Goal

A working Lifecycle Hub on the owner's machine, with no Azure account required. Joiner, mover and leaver changes flow from the simulated HR system through Service Bus to the C# Downstream App, with an audit trail, and the system survives duplicates, bad data and an app outage.

**Dates:** Dec 9 to Dec 17. A thin slice of this goes to Azure in Phase 2 (by Dec 20).

## Phase 1 is done when

1. One command brings up the local stack, and one command tears it down and resets it.
2. Demo scenarios 1 to 6 from `AGENTS.md` Section 12 run locally from scripts: joiner, mover, leaver, app down, duplicate delivery, bad HR row.
3. All unit, contract and integration tests pass locally.
4. The README explains how to run everything locally in a few steps.
5. ADRs exist for every decision made during the phase.
6. The owner can explain every component and walk through each scenario without help.

## Out of scope for Phase 1

* Deploying to Azure, Bicep, managed identity, Entra ID token validation (Phase 2)
* Microsoft Graph and the real directory. Use the fake directory only (Phase 3)
* Reconciliation, findings and audit reporting endpoints (Phase 3). The audit data itself is in scope.
* Application Insights. Use structured local logs that carry the correlation ID. If OpenTelemetry is added, use a console exporter only.

## Local stack

* **SQL Server** in a container (2022 or later) hosting three databases: `hr`, `hub`, `app`
* **Azurite** for Blob Storage (HR file drop) and Functions storage
* **Azure Service Bus emulator** (official Microsoft image) with topic `lifecycle-events` and one subscription per consumer. Check its documented limits before relying on a feature, especially sessions if the owner picks sessions for ordering.
* **Python hub** running with Azure Functions Core Tools (Python v2 programming model)
* **C# Downstream App** running with `dotnet run`
* All configuration through environment variables, with a committed `.env.example` and an uncommitted `.env`. Local development passwords only, never real credentials.

The owner develops on native Windows with Docker Desktop, Git for Windows and PowerShell 7. All developer scripts are PowerShell 7 (`.ps1`, run with `pwsh`) so they work on Windows and in Linux CI. Never write bash-only scripts. Docker Desktop runs Linux containers, so anything that runs inside a container must keep LF line endings.

## Who does what

Each task is marked:

* **Owner-led:** the owner writes the first version. The AI reviews it, finds edge cases and helps with tests. Do not write this code unless the owner asks.
* **Pair:** the AI proposes, the owner approves, then the AI implements in small steps and explains each one.
* **Delegable:** the AI may implement after the owner approves a short plan, then the owner reviews the full diff.

## Tasks, in order

### T0. Orientation (no code)
Read `AGENTS.md` and this plan. Restate the Phase 1 plan in your own words, list anything unclear, and list which tasks are blocked by open decisions. Wait for the owner.

### T1. Repo skeleton (Delegable)
Already in the repo: `AGENTS.md`, `CLAUDE.md`, `README.md`, `.gitignore`, `.gitattributes`, `.editorconfig`, `.claude/` (settings, skills, reviewer agent), `.github/` issue and pull request templates, `docs/adr/` (template and ADRs 0001 to 0005), `docs/glossary.md` and `docs/ai-workflow.md`. Do not recreate these. Add only what is missing:
* Remaining folders from `AGENTS.md` Section 17, with no placeholder files beyond what tools require
* Python project config with `ruff` and `pytest`, and type checking settings
* .NET solution with the app and test projects, nullable reference types on, warnings as errors. Remove the template's sample endpoints and files
* A script or documented `gh` commands to create the label set from `AGENTS.md` Section 16. The owner runs it

The owner creates the milestones, branch protection, secret scanning and Dependabot settings in GitHub.

**Done when:** lint and empty test runs pass for both Python and C#, and the templates appear when opening a new issue or pull request.

### T2. Local stack (Delegable)
* Docker Compose for SQL Server, Azurite and the Service Bus emulator, with health checks
* Service Bus emulator configuration for the topic and subscriptions
* PowerShell 7 scripts in `scripts/` to start, stop and reset the stack, and to create the three databases, for example `pwsh scripts/dev-up.ps1`

**Done when:** one command brings everything up healthy, and a small smoke script can connect to SQL Server, write and read a blob, and send and receive a Service Bus message.

### T3. Decision checkpoint (Owner decides, AI presents)
Before schemas and core logic, present options with tradeoffs for these open decisions from `AGENTS.md` Section 9, then wait:

* **5. Event ordering**
* **6. Idempotency key design**
* **7. HR change detection**
* **9. C# data access and API style**
* **12. Local auth for the SCIM endpoint**
* **13. Database migration tooling**

Decisions 1 to 3 (orphan, leaver and mover policy) affect T8 and T9. Ask about them when those tasks start, not before.

After the owner decides, draft one ADR per decision and update `AGENTS.md` Sections 9 and 10.

### T4. Database schemas (Owner-led, AI reviews)
* `hr`, `hub` and `app` schemas following `AGENTS.md` Section 7, adjusted by the T3 decisions
* System-versioned temporal tables where the brief calls for them
* Constraints and indexes that enforce the invariants (for example the unique idempotency key)
* Seed data for apps and role mapping rules

**Done when:** scripts create all three databases from scratch, and a test confirms temporal history is recorded on update.

### T5. Synthetic HR data generator (Delegable, ask before adding a dependency)
* Deterministic with a seed. Configurable number of workers, departments and job codes
* Writes workers to the `hr` database
* Produces nightly HR files in the agreed format, with an option to inject specific bad rows (missing field, invalid date, unknown department, duplicate worker ID)
* Scenario commands: hire a worker, transfer a worker to another department, terminate a worker

**Done when:** the owner can create a realistic HR population and trigger each scenario with one command.

### T6. Core logic, pure Python with no I/O (Owner-led, AI reviews and adds tests)
* Role mapping: given a person's department and job code, compute desired app roles
* HR change detection: given previous and current HR state, produce joiner, mover, leaver and rehire events
* Idempotency keys and ordering metadata, per the T3 decisions
* HR row validation with clear rejection reasons

**Done when:** unit tests cover normal cases and edge cases (rehire, transfer and termination in the same batch, a worker who changes department twice, unknown department, empty file).

### T7. C# Downstream App with SCIM (Pair, owner writes the PATCH handler first)
* SCIM 2.0 subset: `GET /scim/v2/Users` with `filter=userName eq "..."`, `GET /scim/v2/Users/{id}`, `POST /scim/v2/Users`, `PATCH /scim/v2/Users/{id}` for `active` and `roles`. `ServiceProviderConfig` if needed
* Errors returned in SCIM error format with correct HTTP status codes
* Data access and API style per the T3 decision, against the `app` database
* Local auth mode per the T3 decision. It must be impossible to enable outside the Development environment
* Explain C# idioms as you go (`AGENTS.md` Section 2, rule 4)

**Done when:** xUnit contract tests cover create, filter, get, patch active, patch roles, not found, conflict on duplicate userName and invalid PATCH.

### T8. Hub wiring (Pair)
* **HR ingest function:** runs on a timer and when a file lands in Blob Storage. Validates rows, quarantines bad rows in `hr_ingest_rejection`, applies change detection from T6, records `lifecycle_event` rows and publishes events to `lifecycle-events` with a correlation ID.
* **App provisioner function:** consumes events, computes desired roles, calls the SCIM endpoint, records `provisioning_operation` rows. Idempotent. Retries with backoff. Messages that keep failing go to the dead-letter queue with a reason.
* **Audit writer:** records what happened and when, using the same correlation ID.
* **Fake directory:** an implementation of the directory interface backed by synthetic data.

Ask the owner about decisions 2 and 3 (leaver and mover handling) before implementing those paths.

**Done when:** a hire in HR produces an active account with the mapped roles in the app, and the audit rows tell the whole story with one correlation ID.

### T9. Scenarios and hardening (Pair)
* Scripts and end-to-end tests for scenarios 1 to 6
* App down: stop the C# app during a leaver event, confirm retries, restart it, confirm one deactivation and no duplicate operations
* Duplicate delivery: publish the same event twice, confirm one effect
* Bad HR row: confirm quarantine with a reason and that the rest of the file was processed

**Done when:** all six scenarios pass from a clean reset.

### T10. Basic CI (Delegable)
GitHub Actions on every push and pull request: Python lint and unit tests, C# build and tests. Integration tests that need the local stack can run locally only for now.

**Done when:** CI is green on the main branch.

## Working rhythm

* Start every session by reading `AGENTS.md` and this file, then say which task you are on. In Claude Code, use `/start-session`.
* Finish every session with a short summary: what changed, what tests were added, what is next, and any `TODO(owner):` items. In Claude Code, use `/end-session`.
* If a task grows beyond one reviewable change, stop and propose how to split it.
