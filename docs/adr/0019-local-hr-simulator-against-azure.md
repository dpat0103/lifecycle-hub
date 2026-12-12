# ADR 0019: The HR simulator runs locally against the Azure hr database

**Status:** Accepted
**Date:** 2026-12-12

## In plain language

To make HR changes in Azure, the owner runs the same HR simulator page on their own machine, pointed at the Azure `hr` database and using their own Entra sign-in. Nothing new is deployed, and the simulator's deliberately simple, login-free web page never reaches the internet.

## Context

The joiner scenario in Azure (Phase 2, T8) needs a way to hire a worker in the Azure `hr` database. The HR simulator (`tools/hrsim`) is a developer tool. Its web server listens only on 127.0.0.1 and has no login, by design. It reads `HR_SQL_CONNECTION` from the environment.

## Options considered

1. **Run it locally against Azure:** change only the connection string, using the owner's Entra sign-in (for example `Authentication=ActiveDirectoryInteractive` with ODBC Driver 18 on Windows), with the owner's IP address in the SQL firewall (ADR 0018). Probably no code changes for database actions, to verify: the simulator opens a new connection for each action with a 10-second timeout (`tools/hrsim/hr_database.py`), so interactive sign-in might prompt more than once, and a serverless database resuming from auto-pause can take longer than 10 seconds. Weakness: the owner's own database access is broader than the simulator needs.
2. **Deploy it as another web app:** needs App Service authentication in front of it, a managed identity and its own database grants. More work, and a public page that can change HR data, which then has to be protected.

## Decision

Option 1. Use the owner's Entra sign-in in a local connection string. Not deployed.

## Reasoning

<!-- Draft. Owner to revise in their own words. -->
It reuses a working tool with a configuration change. HR in this project is simulated, so a local console standing in for the HR team is realistic enough, and it avoids publishing an unprotected admin page.

## Consequences

* The runbook documents how to point the simulator at Azure, and how to switch it back.
* The nightly-file action uploads with a Storage connection string (`tools/hrsim/actions.py`). If the file drop is kept in Azure (Phase 2, T5), that action needs an Entra sign-in path either way. ADR 0018 may turn off shared keys, and even if it doesn't, an account key in the local `.env` would break Phase 2's "no secrets in any file" done-when. The owner would also need a Storage Blob data role, because subscription Owner doesn't grant data access.
* The simulator also needs `FAKE_DIRECTORY_PATH` and keeps writing a local fake directory that the Azure hub never reads. That is harmless while directory sync is off in Azure. The runbook should say so.
* The scenario runner (`scripts/run-scenarios.ps1`) still targets the local stack. Scenario 1 is run by hand in Azure in Phase 2 (T8). Pointing the scenario runner at Azure is Phase 4.
