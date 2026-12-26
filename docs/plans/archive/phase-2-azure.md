# Phase 2 Plan: First Azure Slice

> **Archived.** A record of the original plan, not current work. See `docs/plans/roadmap.md`.

> **No longer the next step.** `../roadmap.md` replaced the original phases, and Azure is now listed under "Later" (ADR 0023). The `v0.2.0` tag in T9 no longer applies: that version is now the reporting release.

> **Paused on 2026-12-21.** The Azure dev environment was deleted and the project runs locally only (ADR 0022). The unfinished T4 migration work is on the branch `feat/32-azure-migrate`. Before resuming, recheck the regions, quotas and prices this plan relies on.

Read `AGENTS.md` first. Everything there applies here, especially Section 2 (how we work together), Section 3 (hard rules) and Section 9 (open decisions). This file covers only the current phase.

## Goal

The same codebase that runs locally runs in Azure, with no stored secrets. Bicep creates every resource. The hub and the app authenticate with managed identities and Entra ID tokens. A joiner hired in HR gets an app account with the mapped roles in Azure, and one correlation ID traces it end to end.

**Dates:** Dec 12 to Dec 20. Phase 1 finished early (`v0.1.0`), and reconciliation, the audit query and the web pages from Phase 3 already work locally.

## Phase 2 is done when

1. Deploying `infra/main.bicep` into an empty resource group creates every resource. The only manual steps are the documented bootstrap steps.
2. No secret (password, account key, SAS token or shared access key) appears in any app setting, file or commit. Every Azure connection uses a managed identity or the owner's own Entra sign-in. Connection strings that only name a server and an authentication method are fine, and so is the Application Insights connection string, which grants no read access.
3. The app rejects SCIM and audit calls that lack a valid Entra token with the right app role. Tests prove it, and a manual call with no token returns 401.
4. Scenario 1 (joiner) works in Azure: the hub's audit rows and Application Insights logs show the change under one correlation ID.
5. The local stack behaves as before, and every Phase 1 test and scenario still passes. Tests may be updated where the code they cover changes. CI is green and also builds the Bicep.
6. `docs/runbook.md` covers bootstrap, deploy, teardown and cost. ADRs exist for every decision made in this phase.
7. The owner can explain every Azure resource, every identity and every permission grant.

## Out of scope for Phase 2

* Microsoft Graph and the real directory. The fake directory stays, and directory sync stays off in Azure (Phase 3, decision 8)
* Deploying from GitHub Actions with OIDC. The owner deploys from scripts (Phase 3)
* Application Insights dashboards and alerts, and OpenTelemetry wiring. Phase 2 creates the resources and relies on the built-in Functions and App Service logging, whose log lines already carry the correlation ID (Phase 3)
* Private networking (VNet, private endpoints), unless the owner chooses it at T1
* Operator console sign-in. In Azure the console's JSON views need a function key (Phase 3, `hub/function_app.py`)
* Key Vault, unless a secret turns up that managed identity cannot replace
* Scenarios 2 to 10 in Azure (Phase 4). Try them if time allows, but they don't block this phase

## Owner prerequisites (before T2)

Per `CLAUDE.md`, the owner runs every command that creates, changes or deletes Azure resources. Before T2:

* An Azure subscription, with a budget alert on it
* A region that offers Flex Consumption, Azure SQL serverless and the Azure SQL free offer. Check before choosing
* Rights in the Entra tenant to create app registrations and grant app roles
* Azure CLI with Bicep, signed in with `az login`, plus whatever SQL client T4 picks

## Who does what

Same markers as Phase 1: **Owner-led** (the owner writes the first version), **Pair** (the AI proposes, the owner approves, the AI implements in small steps and explains each one), **Delegable** (the AI implements after the owner approves a short plan; the owner reviews the full diff).

## Tasks, in order

### T0. Orientation (no code)
Read `AGENTS.md`, ADR 0005, ADR 0014, ADR 0015 and this plan. Restate the plan, list what is unclear, and say which tasks are blocked by the T1 decisions. Wait for the owner.

### T1. Decision checkpoint (Owner decides, AI presents)
Present the options with tradeoffs for these open decisions from `AGENTS.md` Section 9, then wait:

* **14. How the Downstream App's Entra app registration is created:** a documented bootstrap script the owner runs once (what ADR 0005 assumed), or the Microsoft Graph Bicep extension, which would amend ADR 0005
* **15. Token validation library in the app:** `Microsoft.Identity.Web`, or `Microsoft.AspNetCore.Authentication.JwtBearer` configured by hand. Either is a new dependency
* **16. Network posture for Phase 2:** public endpoints, or private networking now. Flex Consumption has no fixed outbound IP addresses, so with public endpoints the SQL firewall has to allow all Azure services, and Entra authentication becomes the only gate. SQL uses Entra-only authentication either way (AGENTS.md Section 3, no secrets)
* **17. How HR changes are made in Azure for the demo:** the HR simulator running locally against the Azure `hr` database, or the HR simulator deployed

After the owner decides, draft one ADR per decision and update `AGENTS.md` Sections 9 and 10.

### T2. Bicep for the core resources (Delegable)
`infra/main.bicep` with modules and `infra/params/dev.bicepparam`, following the naming convention in `AGENTS.md` Section 6:

* Log Analytics workspace and Application Insights
* Storage account for the Functions host, the Flex deployment container and the `hr-drop` container. Shared key access off if Flex Consumption allows it (verify)
* Service Bus namespace (Standard), topic `lifecycle-events` and the `app-provisioner`, `audit-writer` and `directory-sync` subscriptions, matching `infra/local/servicebus-config.json` (without the local `smoke` subscription)
* Azure SQL logical server with Entra-only authentication and an Entra admin group or user, plus the `hr`, `hub` and `app` databases on serverless, using the free offer if available
* Linux App Service plan (Basic) and the Downstream App web app on .NET 10, with a system-assigned identity and `alwaysOn: true`, which is off by default (ADR 0014). The plan size is a parameter, with F1 as a fallback (ADR 0021)
* Flex Consumption plan and the hub function app on Python 3.12, with a system-assigned identity (ADR 0015)
* Hub app settings for Azure, including a slower `HR_INGEST_SCHEDULE` than the local 30 seconds. A timer that queries SQL around the clock stops serverless databases from auto-pausing and could use up the free offer's monthly allowance early. Check the free offer's limits and what happens when they run out
* The Downstream App's Entra app registration, service principal, `Scim.Provision` and `Audit.Read` app roles, and their grants to the hub's identity, with the Microsoft Graph extension and `bicepconfig.json` (ADR 0016)
* Role assignments for each identity, each one commented with why it is needed (`AGENTS.md` Section 3, least privilege)
* A budget on the resource group
* If T5 keeps the file drop: the Event Grid subscription for the `hr-drop` container. It can only be created after the hub is deployed, so it goes in a later deployment step (T7)

Add `az bicep build` to CI.

**Done when:** the Bicep builds and `what-if` is clean, and the owner deploys it into an empty resource group.

### T3. Risk check: Flex Consumption (Pair, do this first after T2)
ADR 0015 names two risks. Check both before changing any hub code:

* **ODBC driver:** the owner creates a database user for the hub's managed identity in the `hub` database with one statement (`CREATE USER [<function app name>] FROM EXTERNAL PROVIDER`, the same statement T4 later scripts). Then deploy the hub and confirm that `pyodbc.drivers()` lists a SQL Server driver and that the managed identity can run `SELECT 1`. Do the check on a throwaway branch, and don't merge it
* **Blob trigger source:** confirm, from the documentation or the `azure-functions` library, whether the Python v2 model lets the Blob trigger's source be chosen by an app setting. AGENTS.md Section 14 requires switching between local and Azure to be configuration only

**Done when:** both results are recorded in ADR 0015. If either fails, stop and present the fallbacks from ADR 0015 to the owner before T5.

### T4. Databases in Azure (Pair)
* Choose and propose the SQL client for Azure, for example `go-sqlcmd` with Entra authentication. The `sqlcmd` inside the local container is unlikely to support the owner's Entra sign-in
* Make `scripts/db-migrate.ps1` able to target Azure SQL alongside the local container (ADR 0010 noted this need). In Azure the databases come from Bicep, so the Azure path skips `CREATE DATABASE`, which could otherwise create a database outside the serverless and free offer settings
* A script creates contained database users for the hub's and the app's managed identities with only the roles they need: the hub reads `hr` and reads and writes `hub`, and the app reads and writes `app`
* A deploy step sets the Azure values of the `app` row in the `hub` database (`scim_base_url`, `auth_audience`) with an `UPDATE`, not a migration that hard-codes them. Proposal for the owner to confirm: a non-NULL `auth_audience` is what switches the hub from the dev token to an Entra token for that app

**Done when:** all three databases are migrated in Azure from a clean state by scripts, and the grants are documented.

### T5. Hub: managed identity everywhere (Pair, ask before adding `azure-identity`)
* SQL: connection strings with managed identity authentication, set as configuration only
* Service Bus: triggers use identity-based connection settings (`SERVICEBUS_CONNECTION__fullyQualifiedNamespace`). With those, the plain `SERVICEBUS_CONNECTION` setting doesn't exist, so `hub/lifecycle/settings.py` must accept either a connection string or a namespace. `publisher.py` and `dead_letters.py` gain a managed identity path while keeping the connection string path for the emulator
* App calls: request an Entra token for each app's `auth_audience` and cache it until shortly before it expires. This covers both the SCIM client and the audit client (`hub/lifecycle/app_audit.py`, which calls the app's `Audit.Read` API for the role-holders report). The dev token stays for local use (`hub/function_app.py`, ADR 0011)
* Blob trigger: Event Grid source in Azure and polling locally, chosen by configuration, if T3 found that possible. Otherwise propose leaving the file drop to Phase 3
* Directory sync stays off in Azure until decision 8

**Done when:** unit tests cover token acquisition and caching and the choice between connection paths, and every Phase 1 test and scenario still passes locally.

### T6. App: Entra token validation (Pair, explain the C# as you go)
* First, bring ADR 0005 up to date with the owner. It is still marked Proposed, and it points to decision 12, which ADR 0011 has since settled
* Add an Entra ID JWT scheme (library per decision 15) that validates the issuer (our tenant), the audience (the app registration) and the app roles `Scim.Provision` and `Audit.Read`
* `ScimAuthentication.EnsureConfigured` accepts either Entra auth or dev auth, and dev auth still only in Development (ADR 0011)
* The app's SQL connection uses its managed identity, set as configuration only
* Wire the app to the app registration that T2 declares (ADR 0016). The hub gets both roles: `Scim.Provision` to provision accounts, and `Audit.Read` because the role-holders report reads the app's audit API. Record both grants for the least-privilege record

**Done when:** xUnit tests with locally signed tokens cover a valid token, wrong audience, wrong issuer, expired token and missing role (401 and 403 in SCIM error format), and the existing contract tests still pass.

### T7. Deploy scripts and runbook (Delegable)
* `scripts/deploy-infra.ps1`, `scripts/deploy-app.ps1` and `scripts/deploy-hub.ps1`, which the owner runs. Each prints what it is about to change before changing it
* A `docs/runbook.md` Azure section: bootstrap steps, deploy order (including the Event Grid subscription after the hub, if the file drop is kept), checking health, teardown, and which resources cost money while idle

**Done when:** the owner can go from an empty resource group to a running system by following the runbook alone.

### T8. Joiner in Azure (Pair)
* Hire a worker in the Azure `hr` database (per decision 17), and follow ingest, Service Bus, the provisioner and the app account through the hub's audit rows (SQL queries) and Application Insights. The operator console calls its JSON views without a function key, so in Azure it returns 401 until console sign-in arrives in Phase 3. Pass a key to it only if that turns out to be a small change
* Measure how long the joiner takes, including a cold start, against the "within seconds" target
* List which Phase 1 behaviors relied on the Service Bus emulator (dead-lettering, delivery count, lock renewal) and confirm the ones the joiner path uses

**Done when:** scenario 1 passes in Azure and the findings are written up in `docs/architecture.md`.

### T9. Release (Delegable)
Update the README status, tag `v0.2.0`, and write plain-language release notes.

## Working rhythm

Same as Phase 1. Start each session with `/start-session` and end with `/end-session`. If a task grows beyond one reviewable change, stop and propose how to split it. The AI never runs Azure commands that create, change or delete resources. It prepares the command or script and the owner runs it.
