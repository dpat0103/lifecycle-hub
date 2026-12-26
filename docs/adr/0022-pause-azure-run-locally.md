# ADR 0022: Pause Phase 2 and run Lifecycle Hub locally only

**Status:** Accepted
**Date:** 2026-12-21

## In plain language

The deadline that Phase 2 was racing toward no longer applies, so the Azure dev environment was deleted to stop all cloud spending. Lifecycle Hub now runs only on a developer machine, which already works end to end. The Bicep and the Azure-specific code stay in the repository, unused, so Azure can come back later with one deployment.

## Context

Phase 2 deployed the dev environment (`rg-lifecyclehub-dev`) to a pay-as-you-go subscription: an Azure SQL server with three databases, Service Bus Standard, a storage account, a Flex Consumption Function App, a B1 App Service in West US 2, Log Analytics and Application Insights (ADR 0021). The B1 plan billed about $12 a month whether or not anything ran, and the Service Bus Standard base charge would start once the 12 months of pay-as-you-go free services end (`docs/azure/deploy.md`, "What costs money while idle"). The schedule in `AGENTS.md` Section 14 was set by an external demo date that no longer exists, and the owner wants to keep developing the project without paying for an idle environment.

Phase 1 already runs every component locally against the same engines: SQL Server in a container, Azurite and the Service Bus emulator (`docs/plans/archive/phase-1-local.md`).

## Options considered

1. **Delete the environment, keep the Azure code dormant:** no cloud cost. `infra/`, the Azure paths in the hub and the app, and `docs/azure/setup-checklist.md` stay, so resuming is a redeploy. The cost is code that isn't exercised against Azure and may drift.
2. **Delete the environment and remove the Azure code:** a smaller codebase, but resuming means recovering it from history and re-deciding much of ADRs 0014 to 0021.
3. **Keep the environment and scale it down:** F1 removes the B1 charge but brings its sleep and daily CPU limits, and the environment still needs upkeep and later the Service Bus base charge, for an environment nobody uses.

## Decision

Option 1. On 2026-12-21 the resource group `rg-lifecyclehub-dev` (with its budget and role assignments) and the Entra app registration `lifecyclehub-app-dev` were deleted. The unfinished migration work for T4 is kept on the branch `feat/32-azure-migrate`. Phase 2 is paused, and `docs/plans/archive/phase-1-local.md` and the local stack are the way to run the project.

## Reasoning

The date that Azure work was racing toward no longer applies, and an idle environment still costs money. The local version already shows the whole system working, so the project can keep growing without a cloud bill. The Azure code stays because the design work behind it is still useful if the project returns to the cloud.

## Consequences

* Nothing in Azure costs money. The subscription itself still exists; cancelling it is a separate decision.
* Local development is unchanged: `pwsh scripts/dev-reset.ps1` and `pwsh scripts/start-all.ps1`. Work from later phases that can be built and tested locally may continue; anything that needs Azure waits until Phase 2 resumes.
* ADRs 0019 (HR simulator against the Azure `hr` database) and 0020 (daily timers in Azure) are dormant, not superseded: they apply again when Azure does.
* The app registration was deleted with `az ad app delete --id <appId>`. Entra keeps it in deleted items for 30 days (until about 2027-01-20), and a redeploy in that window may collide with it: wait, permanently delete it from deleted items, or change its name.
* The T4 migration work on `feat/32-azure-migrate` is unmerged and untested against Azure.
* The Bicep, Entra token validation and the Azure migration mode are untested against real Azure until Phase 2 resumes. Before resuming, run `az bicep build` and a what-if, and recheck regions, quotas and prices, since ADRs 0015 and 0021 depend on them.
* Behavior that only emulators have confirmed (`docs/architecture.md`) stays unconfirmed in Azure.
* The Entra group `sqladmins-lifecyclehub-dev` still exists because the CLI session lacked rights to delete it. It costs nothing and can be reused or deleted in the portal.
