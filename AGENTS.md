# Lifecycle Hub: Project Brief for AI Coding Assistants

Working name: **Lifecycle Hub**. An access governance project built on Python, SQL Server and Power BI.

This file is the source of truth for Claude, Codex or any AI assistant working in this repo. Read it fully before making changes.

## 1. What this project is

Companies struggle to answer three questions: who has access to what, should they still have it, and can we prove it? Lifecycle Hub collects access data from every system, flags what is wrong, gets it fixed or reviewed, and reports the results.

It has four parts:

* **Lifecycle:** when a person joins, changes roles or leaves, every connected app is updated automatically. *Built, with one app today.*
* **Reconciliation:** each system is compared with what should be true. Differences are recorded, and fixed where policy allows. *Built for connected apps, planned for vendor files.*
* **Certification:** people review access and approve or revoke it, and removals are verified. *Planned.*
* **Reporting:** a Power BI report shows the state of access, the trends and the evidence. *Next, not started.*

One-line pitch: *It gives people the right access, catches when that access drifts, and proves it is still right.*

Framing: this is an **access governance project with an audit trail**, using synthetic data. Do not describe it as enforcing or certifying regulatory compliance, or as replacing a security program. When describing it, always separate what is built from what is planned.

## 2. How we work together (read this first)

The owner of this repo is the designer and decision maker. AI assistants accelerate implementation. They do not choose the architecture.

**Rules for the AI assistant:**

1. **Propose before building.** For anything beyond a small, local change, first describe the approach, the alternatives considered and the tradeoffs. Wait for approval before writing the code.
2. **Never make an open decision silently.** Section 9 lists decisions the owner has not made yet. If a task depends on one, stop and ask. Do not pick a default and move on.
3. **Explain the code.** After writing anything non-trivial, summarize what it does, why it is shaped that way and what could go wrong. Be ready to answer "why" questions with real tradeoffs, not restatements.
4. **Teach the reporting side.** The owner is strong in Python and learning Power BI. The owner builds the data model, DAX measures and pages. Explain the concept, suggest the next step and review the result instead of handing over a finished report. Check that every number agrees with SQL.
5. **Keep changes small.** Aim for focused changes that can be reviewed in one sitting. If a change will be large, propose how to split it first.
6. **No new dependencies without asking.** Name the package, why it is needed and the alternative.
7. **Tests come with the code.** Every behavior change includes tests (Section 11). Do not mark work done while tests fail.
8. **Leave markers, not guesses.** When something needs an owner decision mid-task, leave a `TODO(owner):` comment with the question and continue only on parts that do not depend on it.
9. **Record decisions.** When the owner makes a design decision, draft a short Architecture Decision Record in `docs/adr/` for the owner to review and edit. The owner has final say on the wording.
10. **Stay honest.** If you are unsure how an Azure service behaves, say so and point to what should be verified in the docs. Do not invent API behavior, limits or prices.

## 3. Hard rules

* **Synthetic data only.** All people, names and emails are generated. No real personal data anywhere, including test fixtures and screenshots.
* **Nothing from any current or previous employer.** No code, data, names, file layouts, processes or designs. Build from public standards (SCIM 2.0, Microsoft Graph) and first principles.
* **No secrets in code, config files or commits.** Use managed identity wherever possible and Key Vault for anything else.
* **All Azure infrastructure is defined in Bicep.** Nothing is created by hand in the portal except one-time bootstrap steps, which must be documented.
* **Least privilege.** Every identity gets only the permissions its job needs, and each grant is documented.

## 4. Architecture overview

The diagram shows the original Azure design. Today the same components run locally on emulators (ADR 0022), and the directory is a fake one. Planned changes, by release (`docs/plans/roadmap.md`):

* **`v0.2.0`:** a `reporting` schema of SQL views in the hub database, read by Power BI Desktop.
* **`v0.3.0`:** a Python Downstream App that can act as several connected apps (ADR 0024), and a disconnected vendor app known only through file exports.
* **`v0.4.0`:** certification campaigns in the hub.

```
 HR system of record (Azure SQL, hr database)
   + nightly HR file drop (CSV or XML in Blob Storage)
        |
        v
 HR ingest (Python, Azure Functions)
   diffs HR state against hub state, emits lifecycle events
        |
        v
 Service Bus topic: lifecycle-events
        |
        +--> app provisioner (Python)  ---- SCIM 2.0 ---->  Downstream App (C#, ASP.NET Core)
        |                                                    users and roles in Azure SQL (app database)
        +--> directory sync (Python)   ---- Microsoft Graph ---->  Entra ID
        |
        +--> audit writer (Python)  -->  hub database (Azure SQL)

 Reconciliation (Python, timer-triggered)
   reads HR, Entra ID (Graph) and each app (SCIM GET)
   compares actual state to desired state, records findings,
   remediates according to policy

 Observability: Application Insights with one correlation ID from the HR change through every operation
```

### Components

* **HR system of record (simulated).** An `hr` database in Azure SQL plus a nightly file drop in Blob Storage, because real HR feeds often arrive as batch files. HR is the source of truth for employment status, department and job.
* **HR ingest (Python, Azure Functions).** Detects changes in HR data, validates rows, quarantines bad rows without failing the whole batch, and publishes joiner, mover, leaver and rehire events.
* **Service Bus topic `lifecycle-events`.** Decouples detection from action. Each consumer has its own subscription, retries and dead-letter queue.
* **App provisioner (Python).** Turns lifecycle events into SCIM calls against each downstream app, using role mapping rules to decide which roles a person should hold.
* **Directory sync (Python).** Reads and, if approved (Section 9), updates Entra ID through Microsoft Graph.
* **Downstream App (C#, ASP.NET Core).** A small internal application with its own users and roles in Azure SQL. It exposes a SCIM 2.0 endpoint so the hub can provision it. Python replaces it in `v0.3.0` (ADR 0024); until then it gets fixes only.
* **Reconciliation (Python, timer-triggered).** The safety net. Events can be missed, so a scheduled job compares every system against the desired state and records findings: orphan accounts, leavers with active access, role drift, missing accounts and directory mismatches.
* **Hub database (Azure SQL).** People, role mapping rules, observed app accounts, lifecycle events, provisioning operations, reconciliation runs and findings. Key tables are system-versioned temporal tables so history is queryable.
* **Reporting.** An endpoint or page that answers "who had role X in app Y on date Z" and lists open findings.

## 5. Tech stack and language split

* **Python 3.12** for the hub: Azure Functions, ingestion, provisioning, reconciliation, Graph access, reports. Libraries to prefer: `azure-functions`, `azure-servicebus`, `azure-identity`, `pyodbc` or SQLAlchemy with the SQL Server dialect, `httpx`, `pydantic`. Confirm with the owner before adding others.
* **C# on .NET 10** for the current Downstream App only, until Python replaces it in `v0.3.0` (ADR 0024). Do not add new C# features.
* **Power BI Desktop** for the report, reading SQL views. Reshaping belongs in the views, and totals and averages belong in DAX.
* **Azure SQL Database** for all relational data. Use SQL Server features where they add value: system-versioned temporal tables, proper constraints, indexed foreign keys.
* **Azure Service Bus (Standard tier)** for messaging. Standard tier is required for topics.
* **Bicep** for infrastructure. **GitHub Actions** with OIDC federated credentials for CI/CD, no stored cloud secrets.
* **Application Insights** with OpenTelemetry for traces, logs and metrics.

## 6. Azure resources (paused)

Nothing is deployed (ADR 0022). This section applies only if the owner resumes Azure.

* One resource group per environment (start with `dev`).
* Azure SQL logical server with three databases: `hr`, `hub`, `app`. Separate databases on purpose, so each system owns its data like real systems do. Check the Azure SQL free offer and serverless tier to control cost.
* Service Bus namespace (Standard) with topic `lifecycle-events` and one subscription per consumer.
* Function App (Python, Flex Consumption plan) for ingest, provisioner, directory sync, audit writer and reconciliation (ADR 0015).
* App Service (Linux, Basic tier) for the C# Downstream App (ADR 0014).
* Storage account for the HR file drop and Functions storage.
* Key Vault for any secret that cannot be replaced with managed identity.
* Application Insights and a Log Analytics workspace.
* Entra ID app registrations:
  * Hub identity to call Microsoft Graph with the minimum application permissions (start with reading users and groups).
  * Downstream App API registration that exposes the app roles `Scim.Provision` and `Audit.Read`, granted only to the hub's managed identity and declared in Bicep (ADR 0016). The app validates Entra tokens on every SCIM and audit request, so there is no shared bearer secret.
* Budget with alerts on the subscription. Cost awareness is part of the design.

Naming convention: `<type>-lifecyclehub-<env>`, for example `sb-lifecyclehub-dev`, `sql-lifecyclehub-dev`, `func-lifecyclehub-dev`.

## 7. Domain model (starting proposal, owner to finalize)

### hr database (simulated HR system)
* `worker`: worker_id (HR key), first_name, last_name, work_email, department, job_code, manager_worker_id, employment_status (active, leave, terminated), start_date, end_date. Temporal.

### hub database
* `person`: person_id, hr_worker_id (unique), entra_object_id (nullable), user_principal_name, status, department, job_code. Temporal.
* `app`: app_id, name, scim_base_url, auth audience.
* `role_mapping_rule`: rule_id, department (nullable), job_code (nullable), app_id, app_role, priority, is_active. Temporal, so changes to access policy are auditable too.
* `app_account`: app_id, external_id, person_id (nullable for orphans), is_active, roles snapshot, last_seen_at. This is observed state from the last read of each app.
* `lifecycle_event`: event_id, person_id, event_type (joiner, mover, leaver, rehire), source (database change or file), detected_at, payload, idempotency_key (unique), correlation_id.
* `provisioning_operation`: operation_id, event_id, app_id, action (create, update_roles, deactivate, reactivate), status (pending, succeeded, failed, dead_lettered), attempt_count, last_error, completed_at, correlation_id.
* `reconciliation_run`: run_id, started_at, finished_at, status, counts per finding type.
* `reconciliation_finding`: finding_id, run_id, finding_type (orphan_account, leaver_active, role_drift, missing_account, directory_mismatch), person_id, app_id, details, resolution (open, auto_remediated, manually_resolved, accepted), resolved_at.
* `hr_ingest_rejection`: rejection_id, batch_id, row_number, raw_row, reason, received_at.

### app database (Downstream App, owned by the C# service)
* `users`: id, external_id, user_name, display_name, email, active, created_at, updated_at. Temporal.
* `user_roles`: user_id, role_name, granted_at. Temporal.

Desired state is computed: a person with active HR status should hold exactly the app roles that their department and job code map to. Everything else is drift.

### Planned additions

Outlines only. Each is designed in the release that needs it.

* **`v0.2.0`:** `reporting` views over the hub tables.
* **`v0.3.0`:** the person's manager in the hub (HR has it, but the `person` table does not store it), and an owner for each app and role.
* **`v0.4.0`:** approved exceptions, campaigns, review items, decisions and evidence. Desired state then becomes: mapped roles, plus approved exceptions, minus revoked access.

## 8. Core behaviors and invariants

* **HR is the source of truth** for employment status, department and job. The hub never overrides HR.
* **At-least-once delivery is assumed.** Every consumer is idempotent. Applying the same event twice must have the same effect as applying it once.
* **Per-person ordering matters.** Events for the same person must not be applied out of order (a leaver must not be undone by a late joiner). See Section 9 for the ordering decision.
* **Failures are visible, never silent.** Retries use backoff. Messages that keep failing go to the dead-letter queue with the reason, and appear on the health view.
* **One bad record never blocks the batch.** Invalid HR rows are quarantined in `hr_ingest_rejection` with a reason, and the rest of the batch is processed.
* **Reconciliation catches what events miss.** It reads actual state from every system rather than trusting the hub's own records.
* **Every change is traceable.** One correlation ID flows from the HR change through events, SCIM calls and audit rows, and shows up in Application Insights.

## 9. Open decisions (owner decides, AI must ask)

Do not implement anything that depends on these until the owner decides. When decided, record an ADR and move the item to Section 10.

Items keep their original numbers so earlier references stay valid. Decided items are listed in Section 10.

* **8. Entra ID write scope:** read only for reconciliation, or also disable accounts on leave. Until decided, directory sync and reconciliation only read the directory. Not needed before Entra ID work starts.
* **18. Where simulated history lives (`v0.2.0`, T1):** in the working hub database, or in a separate, empty set of databases with the same schema. In the working database, the next reconciliation run would close simulated open findings it can't see in the real systems. `scripts/db-migrate.ps1 -Suffix _demo` can already create the separate set. Either way the local container keeps no data after a reset, so the history must be regenerated.
* **19. How the Power BI report is stored (`v0.2.0`, T1):** a single `.pbix` file, which is binary and can contain imported data, or a Power BI project (`.pbip`), which is a folder of text files that can be reviewed in a pull request.
* **20. How a revoke overrides a role mapping rule (`v0.4.0`):** reconciliation restores any role a rule grants, so a revoke needs a stored override, a rule change, or both.
* **21. Web framework for the Python Downstream App (`v0.3.0`):** the standard library, as the HR simulator uses, or a framework such as FastAPI, which is a new dependency.
* **22. Which SQL login Power BI uses (`v0.2.0`, T1):** the local `sa` login, which breaks the least privilege rule in Section 3, or a new read-only login limited to the `reporting` schema.
* **23. How one Python app acts as several connected apps (`v0.3.0`):** a database per app, in line with ADR 0003, or one database with an app column.

## 10. Decision log

Decisions made so far (details in `docs/adr/`):

* Hub logic in Python, Downstream App in C# (Python from `v0.3.0`, ADR 0024). They communicate only through SCIM 2.0 over HTTPS, so either side can be replaced.
* The hub calls the app's SCIM endpoint directly instead of relying on Entra ID's built-in provisioning service (that service needs Entra ID P1 licensing and would hide the integration logic this project is meant to show).
* Separate databases for HR, hub and app.
* Temporal tables for audit history.
* Authentication between hub and app uses Entra ID tokens from the hub's managed identity, not a shared secret.
* Decisions 5 and 6: per-person ordering by HR version numbers checked in the hub, and idempotency key `<hr_worker_id>:<event_type>:v<hr_version>` (ADR 0006, ADR 0007).
* Decision 7: HR change detection by full snapshot diff for both the database and the file (ADR 0008).
* Decision 9: EF Core with minimal APIs in the Downstream App (ADR 0009).
* Decision 13: plain versioned SQL scripts applied by a PowerShell runner (ADR 0010).
* Decision 12: a development-only bearer token for the local SCIM endpoint that cannot be enabled outside Development (ADR 0011).
* Decisions 2 and 3: leavers are deactivated immediately and kept with their roles; movers get new roles granted before old roles are removed, in one operation (ADR 0012).
* Decisions 1 and 4: orphan and missing accounts are reported; role drift and active leavers are auto-remediated (ADR 0013).
* Decision 10: the Downstream App runs on Linux App Service, Basic tier (ADR 0014).
* Decision 11: the hub runs on the Azure Functions Flex Consumption plan (ADR 0015).
* Decision 14: the Downstream App's Entra app registration, its app roles and their grants to the hub are declared in Bicep with the Microsoft Graph extension (ADR 0016).
* Decision 15: the Downstream App validates Entra tokens with ASP.NET Core's JwtBearer handler, configured explicitly (ADR 0017).
* Decision 16: Phase 2 uses public endpoints with key and password authentication turned off for SQL and Service Bus, and for Storage and deployments where the platform allows, so Entra identity is the gate; the hub's HTTP endpoints keep function keys until Phase 3 (ADR 0018).
* Decision 17: the HR simulator runs locally against the Azure `hr` database with the owner's Entra sign-in (ADR 0019).
* In Azure, the hub's ingest and reconciliation timers run once a day so the free serverless databases can pause, and demos start them on demand (ADR 0020).
* The subscription is upgraded to pay-as-you-go because the free trial allows no App Service plans; dev keeps Basic (B1) in West US 2, the only resource outside Central US, because Central US has no App Service quota (ADR 0021).
* Phase 2 is paused and the Azure dev environment is deleted; the project runs locally only, and the Bicep and Azure code stay for when it resumes (ADR 0022).
* The project focuses on access governance: reporting first, then vendor reconciliation, then certification (ADR 0023).
* Python replaces the C# Downstream App in `v0.3.0`, behind the same SCIM contract (ADR 0024).

## 11. Testing strategy

* **Unit tests** for pure logic, written first where practical: role mapping, desired state computation, HR diffing, reconciliation comparison, idempotency key generation. Keep this logic free of I/O so it is easy to test.
* **Integration tests** against real dependencies running locally: SQL Server in a container, Azurite for Storage, and the Service Bus emulator if it fits (verify its current status before relying on it).
* **SCIM contract tests** for the C# app (xUnit), covering create, filter by userName, patch active and patch roles, plus error responses in SCIM format.
* **Scenario tests** for each demo scenario in Section 12, runnable end to end in the dev environment.
* Python: `pytest`, `ruff` for lint and format, type hints throughout. C#: xUnit, `dotnet format`, nullable reference types enabled, warnings treated as errors.
* CI runs all of it on every push and pull request.

## 12. Demo scenarios (these are the acceptance tests)

1. **Joiner:** a new HR worker gets an app account with the mapped roles within seconds.
2. **Mover:** a department change removes old roles and grants new ones.
3. **Leaver:** a termination deactivates the account in every app, with timestamps in the audit trail.
4. **App down:** the C# app is stopped during a leaver event. The hub retries, succeeds when the app returns, and creates no duplicate operations.
5. **Duplicate delivery:** the same event delivered twice produces one effect.
6. **Bad HR row:** an invalid row in the nightly file is quarantined with a reason while the rest of the file is processed.
7. **Drift:** a role granted directly in the app database is caught by reconciliation and handled per policy.
8. **Orphan:** an app account with no HR record is reported as a finding.
9. **Audit query:** answer "who had role X in app Y on date Z" from temporal history.
10. **Rebuild:** deploy the whole environment from Bicep into an empty resource group. *Paused with Azure.*

Planned:

11. **Report (`v0.2.0`):** pick a number on the Overview page and drill through to the people, changes and timestamps behind it.
12. **Vendor file (`v0.3.0`):** a messy vendor export is ingested, bad rows are quarantined and each discrepancy becomes a finding with an owner.
13. **Fixed by hand (`v0.3.0`):** access removed manually in the vendor app is confirmed by the next export.
14. **Certification (`v0.4.0`):** a campaign runs from launch to closure, including a reassignment and an overdue review.
15. **Revoke that lasts (`v0.4.0`):** a revoked role is removed, verified and not restored by reconciliation.

## 13. Scope

**In scope:** one HR source (database plus file), connected apps over SCIM, a disconnected vendor app through files, the hub, reconciliation, access certification, approved exceptions as an input to certification, Power BI reporting, CI.

**Later, not scheduled:** Entra ID through Microsoft Graph, reminder automation, assisted review, Azure deployment.

**Out of scope:** a self-service access request portal, privileged access management, single sign-on configuration for apps, segregation of duties analysis, any claim of regulatory compliance.

## 14. Development approach and releases

**Local first.** The project runs locally. The design still allows one codebase to run both locally and in Azure. Switching between them is a configuration change (connection settings, `DefaultAzureCredential`), never a code change.

* Locally, use the same engines as the cloud wherever possible: SQL Server in a container, Azurite for Storage, the Azure Service Bus emulator, Azure Functions Core Tools.
* Microsoft Entra ID and Microsoft Graph cannot run locally. The directory sits behind an interface, with a fake directory backed by synthetic data locally and real Microsoft Graph in Azure.
* Emulators differ from the cloud services. Anything that depends on emulator behavior must be confirmed in Azure.
* **Development happens on native Windows. Azure runs Linux.** Code must be cross-platform: no hard-coded path separators or drive letters, no reliance on case-insensitive file names. Developer scripts are PowerShell 7 (`pwsh`), which runs on Windows, Linux and in GitHub Actions. Line endings are normalized to LF by `.gitattributes`.

`docs/plans/roadmap.md` lists the releases. Work only on the active one unless the owner says otherwise. Where a skill or agent says "phase plan", read the active release plan, and where one says "phase milestone", use the release milestone.

* **Active:** `v0.2.0` Reporting. Plan: `docs/plans/v0.2-reporting.md`.
* **Next:** `v0.3.0` Vendor reconciliation, `v0.4.0` Access certification, `v1.0.0` Showcase.
* **History:** the project began with four dated phases. Phase 1 shipped as `v0.1.0` (`docs/plans/phase-1-local.md`). Phase 2, Azure, is paused (`docs/plans/phase-2-azure.md`, ADR 0022). The roadmap replaces the phases (ADR 0023).

There are no fixed dates. A release ships when its "done when" list is true.

## 15. Definition of done for any feature

* Behavior matches this brief and any related ADR.
* Tests added and passing locally and in CI.
* Logs and traces include the correlation ID. Failures are visible in local logs, and in Application Insights once deployed.
* Infrastructure changes are in Bicep.
* README or docs updated if behavior or setup changed.
* The owner can explain how it works and why it was built that way.

## 16. Git and GitHub workflow

The history should read like a professional team's: every change traceable to a reason, small enough to review, and explained for both technical and non-technical readers.

The shared engineering standards at the end of this file are the rules for issues, labels, branches, commits, pull requests, credit, screenshots, releases and decisions. This section adds only what is specific to Lifecycle Hub, and says so where it differs.

### Issues
* Each release is a GitHub milestone. Release plan tasks (T1, T2 and so on) map to issues. The Phase 1 to Phase 4 milestones belong to the original plan.
* Bugs found by deliberately breaking the system are logged the same way as any other bug.
* Decision issues hold the discussion for an item in Section 9 and close with a link to the ADR.
* **Labels:** new issues use the shared `type:` and `priority:` labels. Issues opened before #43 still carry the original labels (`feature`, `bug`, `chore`, `docs`, `decision`, `test`) Relabeling them is not planned yet.
* **Project details in issues:** feature issues name the release and task id (for example `v0.2.0`, T3) and any Section 9 decisions they depend on. Decision issues name their Section 9 item. Bug issues say how the bug was found (normal use, a test, or deliberately breaking the system).

### Branch protection
* GitHub Free cannot enforce branch protection on a private repository, so nothing on GitHub stops a push to `main`. The rule still applies: every change arrives through a pull request, and the owner's Claude Code settings block pushes straight to `main`.

### Commits and credit
* No commit messages that mention people, employers or anything outside the project.
* This repository has no standing agreement for AI attribution, so commits, pull requests and issues carry none (standards section 7). `docs/ai-workflow.md` describes how assistants are used across the project as a whole.

### Pull requests
* This repository uses the shared pull request template and issue forms from dpat0103/.github. Fill in every section.
* Changes to the HR simulator, operator console or app admin pages include before-and-after screenshots made with synthetic data (standards section 8).
* Assistants may merge finished PRs for the owner under section 6 of the shared standards. The owner can ask to review any PR first, and leaves review comments where something needs explanation or change.

### Releases
* Tag each release in `docs/plans/roadmap.md` when its "done when" list is true.
* Each tag gets GitHub release notes in plain language: what works now, what changed, known limitations.

### Documentation for every audience
* **README:** starts with a plain-language explanation of the problem and what the system does, then a diagram, then how to run it, then links to deeper docs.
* **`docs/architecture.md`:** components, data flow, and how failures are handled.
* **`docs/glossary.md`:** terms like joiner/mover/leaver, SCIM, idempotency, dead-letter queue and temporal table, explained simply.
* **`docs/adr/`:** one short record per decision.
* **`docs/runbook.md`:** how to run, reset, deploy and troubleshoot.
* **`docs/demo-script.md`:** the scenarios, step by step.

### Code clarity
* Every module starts with a short docstring or comment saying what it is responsible for and how it fits the system.
* Public functions and classes have docstrings. Comments explain **why** something is done a certain way, especially around failure handling, idempotency and ordering. Do not add comments that restate the code.
* Names are descriptive and match the domain language in this brief.

### Keeping the repo clean
* No dependency, file, service or tool without a stated reason. Remove template leftovers (for example the default sample endpoints in a new ASP.NET Core project).
* No dead code, no commented-out code, no catch-all `utils` modules.
* No badge walls, emoji-heavy docs or marketing language in the README.
* Formatting and linting are enforced in CI, so style never comes up in review.
* Enable GitHub secret scanning with push protection and Dependabot alerts. Never commit `.env` files or credentials.

## 17. Repo layout (proposal)

```
/infra            Bicep modules and environment parameters
/hub              Python Azure Functions app (ingest, provisioner, directory sync, audit, reconciliation)
/hub/core         pure logic with no I/O (mapping, diffing, reconciliation)
/app              C# ASP.NET Core Downstream App with SCIM endpoint (Python from v0.3.0)
/app.tests        xUnit tests for the app
/db               SQL schema and migration scripts for hr, hub and app databases
/scripts          PowerShell 7 developer scripts (start, stop and reset the local stack, demo scenarios)
/tools            HR simulator, demo scenarios and local stack checks
/docs/adr         Architecture Decision Records
/docs/plans       roadmap and release plans
/docs             architecture diagram, runbook, demo script
/.github          CI/CD workflows
```

<!-- standards:start v1.1.0 | synced from dpat0103/.github; edit STANDARDS.md there, not here -->

## Engineering standards

These rules apply to every repository owned by dpat0103, for the owner and for every AI coding assistant (Claude Code, Codex or any other). The source of truth is `STANDARDS.md` in [dpat0103/.github](https://github.com/dpat0103/.github). Project repositories carry a synced copy: change the rules there, never in a project's copy.

A project's own section in its `AGENTS.md` may add rules or override one of these for that project. When it does, it says so explicitly.

### 1. Who decides

- The owner decides product scope, architecture, new dependencies, data and privacy handling, public visibility, releases and deployments.
- Assistants propose and implement. For anything beyond a small, local change, describe the approach, one alternative and the tradeoffs, then wait for approval before writing code.
- Never make an open decision silently. If a task depends on something the owner has not decided, stop and ask, or leave a `TODO(owner):` comment with the question and continue only on the parts that do not depend on it.
- Assistants have the owner's standing permission to commit, push working branches, open pull requests and merge them on the owner's behalf, without asking each time. This covers work the owner asked for, once it meets the merge conditions in section 6. If the owner says to hold or wants to review first, wait.
- Never deploy, publish a release, change repository settings or create cloud resources unless the owner asks for that specific action in the current conversation. A deployment that the repository already runs automatically when `main` changes counts as part of the merge; starting any other deployment does not.
- Never force-push, and never push directly to `main`: changes reach it through a pull request, except the first setup commit of a new repository (section 4).
- Be honest about what was and was not done. Never report a test, check or review that did not happen.
- The owner takes credit for the work. Never add AI attribution anywhere without the owner's confirmation (section 7).

### 2. Issues

- Every change starts as an issue, except Dependabot updates, standards syncs and one-line typo fixes.
- One issue fits one reviewable pull request. If it will not, split it, or make it an epic whose parts are GitHub sub-issues.
- **Feature:** the problem or user story ("As [who], I need [what], so that [why]"), two to five testable acceptance criteria as a checklist, and what is out of scope. For a visible feature, add a screenshot of the current screen or a rough mockup when it makes the request clearer (section 8).
- **Bug:** steps to reproduce, expected and actual behavior, and evidence: log lines and data as text, and a screenshot when the problem is visible (section 8). After the fix, add the root cause to the issue. Every bug fix adds a regression test.
- **Decision:** the question in plain language, why it matters and the options. It closes with a link to the ADR (section 10).
- Give every issue exactly one `type:` label and the milestone it is planned for. Add `area:` and `priority:` labels when they help.
- An issue is closed by the pull request that completes it. When closing one without a PR, choose the reason (completed, not planned or duplicate) and leave a one-line comment saying why, with a link to the duplicate or replacement.
- Use fictional or synthetic data in issues, tests, fixtures and screenshots. Never real personal data or secrets.

### 3. Labels

Every repository has the shared set from `config/labels.json` in dpat0103/.github:

- `type:feature`, `type:bug`, `type:chore`, `type:docs`, `type:decision`
- `priority:high`, `priority:medium`, `priority:low`
- `dependencies` (Dependabot)

Each project adds its own `area:<name>` labels. Do not use GitHub's default labels (`enhancement`, `bug`, `good first issue` and so on) for new work.

### 4. Branches

- `main` always works and is always deployable. Nobody commits to it directly; every change arrives through a pull request. The single exception is the first setup commit of a new repository.
- One short-lived branch per issue: `<type>/<issue-number>-<short-slug>`, for example `feat/12-hr-ingest` or `fix/31-duplicate-deactivation`.
- Branch types: `feat`, `fix`, `docs`, `chore`, `refactor`, `test`, `perf`, `ci`, `build`.
- Never name a branch after the tool that wrote it (no `codex/…` or `claude/…`). Branch names describe the work, not who or what did it (section 7).
- Branches are deleted when their pull request merges. Stack a PR on another PR's branch only when the work truly depends on it, and say so in both PR descriptions.

### 5. Commits

- Use [Conventional Commits](https://www.conventionalcommits.org/en/v1.0.0/): `type(scope): subject`, for example `fix(export): keep excluded entries out of the report`. The scope is optional.
- Write the subject in the imperative mood, under about 72 characters, with no trailing period.
- The body explains why, not what. The diff already shows what changed. Add a body for any change that is not obvious.
- Make one logical change per commit. Never mix formatting with behavior changes. Keep tests in the same commit as the behavior they cover.
- Tidy commits freely while a branch is local. Once pushed, add new commits instead of rewriting history. Squash merge cleans up the result.
- When a change is worth a changelog entry, put the entry in the same pull request, not in a separate pull request later.
- Every commit is authored and committed with the owner's configured Git identity, which uses the GitHub noreply email address. Never change Git identity settings, and never author or commit as an assistant.
- Never commit secrets, `.env` files, credentials or real personal data.

### 6. Pull requests

- One pull request per issue. Link it in the description: `Closes #N` when the PR completes the issue, `Refs #N` when it ships only part of it.
- **The title is a Conventional Commit** because it becomes the single squash commit on `main`, for example `feat(search): filter by campus`. GitHub adds the `(#N)` suffix itself.
- Fill in every section of the pull request template. Write the summary so a non-technical reader understands it. Under testing, give the commands actually run and their actual results, and name anything skipped or blocked.
- For changes users can see, attach before-and-after screenshots (section 8).
- Aim for a pull request that can be reviewed in one sitting: roughly 400 changed lines or fewer, excluding lockfiles and generated files. If it grows past that, propose a split.
- Open it as a draft while work continues, and mark it ready when CI passes and the description is complete.
- Before merging or asking the owner to review, run an independent review of the diff (the `reviewer` agent, Claude Code's `/code-review`, or Codex review) and fix or report what it finds.
- The owner or an assistant acting for the owner may merge: **squash merge only**, for example `gh pr merge <number> --squash`. An assistant merges only when all of these are true, and otherwise leaves the pull request open and says why:
  - every CI check has passed; if the repository has no CI, the relevant checks were run locally and passed
  - the independent review is done and its must-fix findings are fixed
  - the description is complete, and no review thread or owner decision is still open
- After merging, the assistant tells the owner what merged, with a link. It never bypasses branch protection or a failing check to merge.
- Merge with the owner's GitHub account, so the owner is the author of the squash commit. The squash commit keeps the PR title and description, so the description follows the same credit rules as commits (section 7).

### 7. Credit and AI attribution

- **The owner takes the credit.** The owner directs the work, decides what ships and is the sole author of every commit, pull request, issue, comment and release in their repositories.
- **No AI attribution without the owner's confirmation.** By default, assistants add no attribution of any kind, including:
  - commit trailers such as `Co-authored-by:`, `Assisted-by:`, `Generated-by:` or session links
  - lines such as "Generated with Claude Code" or "Written by Codex", badges or emoji markers in pull requests, issues, comments, release notes or the README
  - comments in code or docs that name an assistant as the author
- **Asking.** Before adding attribution to a specific commit, pull request or other item, ask the owner and wait for a clear yes. A yes covers only that item.
- **Standing agreements.** Attribution is added without asking only for a process the owner has explicitly agreed to and written down, in the "Project rules" section of the repository's `AGENTS.md` or in the owner's global instructions. The agreement names the process, for example "commits made by the nightly dependency job carry `Assisted-by: OpenAI Codex`". Nothing outside that written scope is covered.
- **Tool defaults do not count as agreement.** When a tool adds attribution by default, turn the default off or remove the attribution before committing or publishing.
- Claiming credit never means misreporting work. Test results, review status and what was or was not checked are always reported accurately.
- The owner must be able to explain the code that ships. When an assistant writes something non-trivial, it explains in the pull request what the code does, why it has that shape and what could go wrong, so the owner can follow it before or after the merge. Never state that the owner read or approved a change unless they did.

### 8. Screenshots and visual evidence

A screenshot belongs in an issue or pull request when it shows the reader something that text cannot. Use these criteria:

| Situation | Screenshot |
| --- | --- |
| A pull request changes what users see: layout, styling, copy, a new page, state or chart | Required: before and after |
| A bug with a visible symptom | Required: the broken state |
| A responsive or theme change | Required: each viewport or theme affected |
| An interaction or animation that a still image cannot show | A short recording (GIF or video) instead |
| A visible feature request | Optional: the current screen or a rough mockup |
| Backend, refactoring, dependencies, CI or docs-only changes | None. Use text evidence |

- Show text as text. Paste terminal output, logs, stack traces and code in code blocks rather than as images, so they can be searched and read by everyone.
- Use fictional data only. Before attaching, crop to the relevant area and check that no real names, emails, tokens, keys, private URLs or personal data are visible.
- Put before and after side by side in a table with the labels "Before" and "After". Give each image alt text that says what to look at, and note the viewport, browser or theme when layout depends on it.
- Assistants capture screenshots by running the app locally (with browser tools or the project's end-to-end tests), save them outside the repository, and attach them with `gh pr create --attach`, `gh issue create --attach` or the matching `edit` and `comment` commands. If the app cannot be run, say so and leave a clearly marked placeholder for the owner instead of skipping the section silently.
- Do not commit screenshots for issues or pull requests to the repository. Images that belong in the README or docs live in `docs/images/`.

### 9. Releases

- Use semantic versioning with a `v` prefix: `vMAJOR.MINOR.PATCH`. Use `0.x` until the main workflows are ready for real users.
- Keep `CHANGELOG.md` in the [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) format, with an `Unreleased` section that each pull request updates when users will notice the change.
- A release is its own pull request, `chore(release): vX.Y.Z`, which moves the Unreleased notes under the new version. After it merges, tag that commit and publish a GitHub release.
- Write release notes in plain language: what users can do now, what changed, known limitations and any upgrade steps. `.github/release.yml` groups generated notes by `type:` label as a starting point.
- A milestone closes when its last issue closes or the release ships.

### 10. Decisions

- Record durable, non-obvious decisions as Architecture Decision Records in `docs/adr/NNNN-short-title.md`, using `docs/adr/0000-template.md`.
- An assistant drafts the ADR from the owner's reasoning, in the owner's words where possible. The owner has final say on the wording.
- When a decision changes, write a new ADR that supersedes the old one. Do not rewrite history.

### 11. Code and repository hygiene

- No new dependency without naming it, explaining why it is needed and giving the alternative. Prefer none.
- No dead code, commented-out code, template leftovers or catch-all `utils` modules.
- Comments explain why, especially around failure handling, retries and data edge cases. Do not add comments that restate the code.
- Every behavior change comes with tests, and work is not done while tests fail.
- Formatting and linting run in CI and pre-commit, so style never comes up in review.
- The README starts with a plain-language explanation of the problem and what the project does, then links to the live demo and shows a screenshot if the project has a user interface, then explains how to run it.
- Repository baseline: a description and topics, a LICENSE for public repositories, squash merge only, automatic branch deletion, a ruleset protecting `main` where the plan allows it, grouped Dependabot updates labeled `dependencies`, CI on every pull request, and secret scanning with push protection.

<!-- standards:end -->
