# ADR 0022: Pause Phase 2 and run Lifecycle Hub locally only

**Status:** Proposed
**Date:** 2026-12-21

## In plain language

The deadline that Phase 2 was racing toward no longer applies, so the Azure dev environment was deleted to stop all cloud spending. Lifecycle Hub now runs only on a developer machine, which already works end to end. The Bicep and the Azure-specific code stay in the repository, unused, so Azure can come back later with one deployment.

## Context

Phase 2 deployed the dev environment (`rg-lifecyclehub-dev`) to a pay-as-you-go subscription: an Azure SQL server with three databases, Service Bus Standard, a storage account, a Flex Consumption Function App, a B1 App Service in West US 2, Log Analytics and Application Insights (ADR 0021). B1 and Service Bus Standard bill whether or not anything runs. The schedule in `AGENTS.md` Section 14 was set by an external demo date that no longer exists, and the owner wants to keep developing the project without paying for an idle environment.

Phase 1 already runs every component locally against the same engines: SQL Server in a container, Azurite and the Service Bus emulator (`docs/plans/phase-1-local.md`).

## Options considered

1. **Delete the environment, keep the Azure code dormant:** no cloud cost. `infra/`, the Azure paths in the hub and the app, and `docs/azure-setup-checklist.md` stay, so resuming is a redeploy. The cost is code that isn't exercised against Azure and may drift.
2. **Delete the environment and remove the Azure code:** a smaller codebase, but resuming means recovering it from history and re-deciding much of ADRs 0014 to 0021.
3. **Keep the environment and scale it down:** F1 and a paused SQL database still leave Service Bus Standard billing, for an environment nobody uses.

## Decision

Option 1. On 2026-12-21 the resource group `rg-lifecyclehub-dev` (with its budget and role assignments) and the Entra app registration `lifecyclehub-app-dev` were deleted. The unfinished migration work for T4 is kept on the branch `feat/32-azure-migrate`. Phase 2 is paused, and `docs/plans/phase-1-local.md` and the local stack are the way to run the project.

## Reasoning

TODO(owner): your reasons in your own words. Draft: the outside deadline is gone, an idle environment still costs money, and the local stack already shows the whole system working; keeping the Azure code means the Phase 2 decisions are not thrown away.

## Consequences

* Nothing in Azure costs money. The subscription itself still exists; cancelling it is a separate decision.
* Local development is unchanged: `pwsh scripts/dev-reset.ps1` and `pwsh scripts/start-all.ps1`.
* The Bicep, Entra token validation and the Azure migration mode are untested against real Azure until Phase 2 resumes. Before resuming, run `az bicep build` and a what-if, and recheck regions, quotas and prices, since ADRs 0015 and 0021 depend on them.
* Behavior that only emulators have confirmed (`docs/architecture.md`) stays unconfirmed in Azure.
* The Entra group `sqladmins-lifecyclehub-dev` still exists because the CLI session lacked rights to delete it. It costs nothing and can be reused or deleted in the portal.
