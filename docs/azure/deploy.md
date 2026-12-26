# Deploying to Azure (paused)

**Paused:** nothing is deployed and the project runs locally only (ADR 0022). This page is kept for when Azure work resumes. It is untested since the environment was deleted.

The owner runs every command here; AI assistants never create, change or delete Azure resources (`CLAUDE.md`). One-time setup of the subscription and tools is in `docs/azure/setup-checklist.md`.

## Deploy the infrastructure

`infra/main.bicep` describes every resource, and `infra/params/dev.bicepparam` holds the dev values.

Deploy as the `deployer@<tenant domain>` work account from `docs/azure/setup-checklist.md`, step 8, not your personal Microsoft account: the deployment creates the Downstream App's app registration, which personal accounts can't deploy (ADR 0016). Check with `az account show --query user.name`. Three values that belong to your tenant and machine are read from environment variables, so they never enter the repository. Set them in the PowerShell window you deploy from. They last only as long as that window, so set them again in a new one:

```powershell
$env:LIFECYCLEHUB_SQL_ADMIN_GROUP_ID = az ad group show --group sqladmins-lifecyclehub-dev --query id --output tsv
$env:LIFECYCLEHUB_OWNER_IP = Invoke-RestMethod https://api.ipify.org   # your public IPv4 address, for the SQL firewall; any "what is my IP" service works
$env:LIFECYCLEHUB_BUDGET_EMAIL = '<address for budget alerts>'
```

Create the empty resource group once, check and preview the change, then deploy. `validate` runs Azure's pre-deployment checks, including App Service quota, and creates nothing:

```powershell
az group create --name rg-lifecyclehub-dev --location centralus
az deployment group validate --resource-group rg-lifecyclehub-dev --parameters infra/params/dev.bicepparam --query properties.provisioningState
az deployment group what-if --resource-group rg-lifecyclehub-dev --parameters infra/params/dev.bicepparam
az deployment group create --resource-group rg-lifecyclehub-dev --parameters infra/params/dev.bicepparam --name lifecyclehub-dev
```

Running the deployment again is safe: it changes only what differs from the templates. The first dev deployment, on 2026-12-14, was named `t2-initial`; use `lifecyclehub-dev` from now on, and read outputs from whichever name you deployed with.

What-if on a deployed environment lists some `Modify` and `Unsupported` entries that aren't real changes: properties Azure fills with defaults (Service Bus and storage settings, extra diagnostic log categories that stay disabled), site settings the preview can't read back, the budget's start date expression, and role assignments whose names depend on the hub's identity. Treat `Create` or `Delete` of a whole resource, or a change to a value the templates set, as real.

What-if doesn't preview the Microsoft Graph resources (the app registration, its service principal and the hub's two role grants); Azure doesn't support what-if for them. They are checked only when the deployment runs. If the deployment fails on `hubScimProvision` or `hubAuditRead`:

* **Principal not found (first deployment):** the hub's new managed identity hasn't reached Microsoft Graph yet. Wait a minute and run the deployment again.
* **Permissions error:** the deployer's Entra role isn't enough to grant app roles. Stop and record the error before choosing a broader role.

The deployment's outputs hold the names, URLs and client ID that later steps need:

```powershell
az deployment group show --resource-group rg-lifecyclehub-dev --name lifecyclehub-dev --query properties.outputs
```

Neither the hub's nor the app's code is deployed yet, and neither can start in Azure because that work was never built, so a stopped or restarting site is expected, not a deployment fault:

* the hub: its settings use managed identity, which the code doesn't read yet
* the Downstream App: it runs as Production, where the development token is refused and Entra token validation doesn't exist yet, so it stops at startup

When your public IP address changes, set `LIFECYCLEHUB_OWNER_IP` again and rerun the deployment; it updates the `AllowOwner` SQL firewall rule in place. Deploying with the variable unset leaves an existing rule as it is, because deployments only add and change, never remove.

The `budgetStartDate` parameter defaults to the first of the current month, because the budget API rejects a start date in an earlier month on a new budget.

If a deployment reports that a storage, SQL or Service Bus name is taken, set `globalNameSuffix` in the parameter file to a few lowercase letters or digits.

## Tear down

```powershell
az group delete --name rg-lifecyclehub-dev
```

This deletes everything in the resource group, including the data in the three databases. A deployment recreates it all.

The app registration `lifecyclehub-app-dev` lives in the tenant, not the resource group, so deleting the group leaves it. It costs nothing, and the next deployment reuses it and grants its roles to the new hub identity.

On 2026-12-21 the environment was torn down for good (ADR 0022): the resource group was deleted, then the registration with `az ad app delete --id <appId>` (the delete by `uniqueName` through Graph was not tried). Entra keeps a deleted registration in its deleted items for 30 days, so a deployment before about 2027-01-20 may collide with it: wait, permanently delete it from deleted items, or change its name. The budget can stay listed after its resource group is gone; `az consumption budget delete --budget-name budget-lifecyclehub-dev --resource-group rg-lifecyclehub-dev` removed it.

## What costs money while idle

| Resource | Idle cost |
| --- | --- |
| App Service plan, Basic B1 | A fixed hourly charge while the plan exists, whether or not the app runs (about $12 a month in West US 2, where it runs because Central US has no App Service quota, ADR 0021). The largest idle cost. With `appServiceSku = 'F1'` it's free, but the app sleeps after 20 idle minutes and stops with HTTP 403 until midnight UTC after 60 CPU minutes in a day (ADR 0021) |
| Service Bus Standard namespace | A fixed monthly base charge, covered for 12 months by the pay-as-you-go free services (750 base-unit hours a month) |
| Function app, Flex Consumption | Nothing while idle (no always-ready instances); executions draw on a monthly free grant |
| SQL databases `hr`, `hub`, `app` | Nothing within the free offer. Each database pauses after 15 minutes without activity, and pauses until next month if its monthly allowance runs out, instead of billing. The hub's timers run once a day for this reason (ADR 0020); during a demo, start ingest and reconciliation on demand |
| Log Analytics and Application Insights | Pay per GB ingested; capped at 1 GB a day |
| Storage account | Pennies |
| Resource group budget | Free; sends alerts at 50%, 80% and 100% of actual cost and 100% of forecast |

Check current prices in the Azure pricing calculator for your region. Deleting the resource group between work sessions brings the cost to zero.

## What would change from the local setup

The design is one codebase that runs in both places, with only configuration and hosting changing (AGENTS.md Section 14). The managed identity and Entra token code this needs was never built.

| Local today | In Azure | What has to change |
| --- | --- | --- |
| SQL Server container, `sa` password | Azure SQL, Entra-only sign-in | Connection strings use managed identity, no passwords |
| Service Bus emulator, connection string | Service Bus Standard | Managed identity instead of a shared key |
| Azurite | Storage account | Managed identity; nightly file via Event Grid |
| `func start` | Function App on Flex Consumption (ADR 0015) | Hosting only |
| `dotnet run` | App Service, Linux Basic (ADR 0014) | Hosting only |
| Dev bearer token (the `TODO(owner)` in `function_app.py`) | Entra token with the `Scim.Provision` role (ADR 0016, 0017) | The one real code change: token issuing in the hub, validation in the app |
| Fake directory JSON | Still the fake directory | Microsoft Graph is not built |
| HR simulator on your machine | Still on your machine, pointed at Azure's `hr` database (ADR 0019) | Configuration |

Things the local stack cannot prove, flagged in the architecture doc: emulator behavior (Service Bus, Azurite) must be confirmed in Azure, and timings on Windows (for example the ~2 s refused-connection delay in the app-down scenario) differ from Linux.
