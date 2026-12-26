# Azure setup checklist (paused)

> **Paused:** Azure work is on hold and nothing is deployed (ADR 0022). The subscription, tools and the group `sqladmins-lifecyclehub-dev` still exist, so a resume starts from this checklist.

This is everything the owner sets up **by hand, once**, before task T2 in `docs/plans/archive/phase-2-azure.md`. It does **not** create the system's resources (SQL, Service Bus, Function App, App Service and so on). Bicep creates those in T2, so don't create them in the portal. At T7 the useful parts of this file move into the bootstrap section of `docs/azure/deploy.md`.

Run every command yourself in PowerShell. Per `CLAUDE.md`, the AI never runs commands that create or change Azure resources.

---

## 1. Microsoft account and Azure subscription

1. Go to <https://azure.microsoft.com/free> and sign up with the Microsoft account you want to own the project. You need a phone number and a credit card for identity checks. Read the current free-account terms on the sign-up page: they change from time to time.
2. Signing up creates two things:
   * an **Entra ID tenant** (the "Default Directory"), where you are a Global Administrator, which covers the plan's requirement to create app registrations and grant app roles
   * a **subscription**, which is what gets billed
3. **Free trial or pay-as-you-go?** The free trial has a credit limit and an end date, and when it ends, resources stop until you upgrade. For a project that runs past the trial, upgrade to pay-as-you-go (portal → *Subscriptions* → your subscription → *Upgrade*). The budget alert in step 4 is your safety net, not the trial limit. **The free trial allows no App Service plan of any size**, so the Downstream App can't deploy until you upgrade (ADR 0021). Upgrading keeps the remaining credit until it expires and removes the spending limit for good.
4. Turn on MFA for your account if it's not already on (Microsoft Authenticator). The tenant's security defaults usually require it anyway.

**Write down** (these aren't secrets, and Bicep parameters will need them):
* Tenant ID: portal → *Microsoft Entra ID* → *Overview*
* Subscription ID: portal → *Subscriptions*

## 2. Tools on this machine

Already installed: .NET SDK, Python 3.12, Azure Functions Core Tools (`func`). Still missing:

**Azure CLI**
```powershell
winget install --exact --id Microsoft.AzureCLI
```
Close and reopen the terminal after this, so `az` is on the PATH.

**Bicep** (installed through the CLI)
```powershell
az bicep install
```

**go-sqlcmd** (the SQL client that supports Entra sign-in, a candidate for T4)
```powershell
winget install --exact --id Microsoft.Sqlcmd
```

Check that everything is there:
```powershell
az version; az bicep version; sqlcmd --version; func --version
```
`func` should report 4.x. Optional: the *Bicep* extension for VS Code, which shows errors as you type.

## 3. Sign in and pick the subscription

```powershell
az login
```
```powershell
az account list --output table
```
```powershell
az account set --subscription "<subscription name or ID>"
```
```powershell
az account show --output table
```

## 4. Budget alert (do this before anything costs money)

Portal → *Cost Management* → *Budgets* → *Add*:
* Scope: the subscription
* Amount: something you're comfortable with, for example 30 (in your billing currency) per month
* Alerts: at 50%, 80% and 100% of **actual** cost, plus 100% of **forecasted** cost, sent to your email

A budget **only sends alerts**. It does not stop spending. The real cost control is deleting the resource group when you're not using it (ADR 0014).

T2 also adds a second budget on the resource group through Bicep.

## 5. Register resource providers

New subscriptions don't always have these turned on, and a deployment fails if one is missing. Registering is free.

```powershell
"Microsoft.Web","Microsoft.Sql","Microsoft.ServiceBus","Microsoft.Storage","Microsoft.Insights","Microsoft.OperationalInsights","Microsoft.EventGrid","Microsoft.Consumption","Microsoft.AlertsManagement" | ForEach-Object { az provider register --namespace $_ }
```
It takes a few minutes. To check:
```powershell
az provider list --query "[?contains('Microsoft.Web Microsoft.Sql Microsoft.ServiceBus Microsoft.Storage Microsoft.Insights Microsoft.OperationalInsights Microsoft.EventGrid Microsoft.Consumption', namespace)].{ns:namespace, state:registrationState}" --output table
```
All should say `Registered`.

## 6. Choose a region

The region has to offer **Flex Consumption**, **Azure SQL serverless** and the **Azure SQL free offer**. Pick one close to you.

1. Regions that offer Flex Consumption:
   ```powershell
   az functionapp list-flexconsumption-locations --output table
   ```
2. From that list, pick one where **your subscription** can create a SQL server. New and trial subscriptions are blocked from busy regions ("Provisioning is restricted in this region"), and the block differs per subscription. This read-only call shows `Available` or the reason it's restricted:
   ```powershell
   $sub = az account show --query id --output tsv
   az rest --method get --url "https://management.azure.com/subscriptions/$sub/providers/Microsoft.Sql/locations/<region>/capabilities?api-version=2021-11-01" --query "{status:status, reason:reason}"
   ```
   Then confirm the free offer in the portal: *Create a resource* → *SQL Database* → look for the free-database banner after choosing that region. **Cancel before you create anything.** Bicep creates the database.
3. Check that the region offers Python 3.12 on Flex Consumption:
   ```powershell
   az functionapp list-flexconsumption-runtimes --location <region> --runtime python --output table
   ```

4. Check that **your subscription** can create the App Service plan there. The portal's Quotas page isn't reliable for this: on 2026-12-14 it showed a B1 limit of 30 in East US 2, but a deployment there failed with a limit of 0. Validating the whole deployment runs the same quota check as a real one and creates nothing (set the environment variables from `docs/azure/deploy.md` first):
   ```powershell
   az deployment group validate --resource-group rg-lifecyclehub-dev --parameters infra/params/dev.bicepparam --query properties.provisioningState
   ```
   If it fails with `SubscriptionIsOverQuotaForSku`, set `appServiceLocation` in `infra/params/dev.bicepparam` to another region and validate again. The app can run in a different region from everything else (ADR 0021).

Write the region down, for `infra/params/dev.bicepparam`.

## 7. Entra group for the SQL admin (recommended)

The SQL server uses Entra-only authentication (no SQL passwords), so it needs an Entra admin. A group is easier to manage than a single user, because you can add or remove people without redeploying.

```powershell
az ad group create --display-name "sqladmins-lifecyclehub-dev" --mail-nickname "sqladmins-lifecyclehub-dev"
```
```powershell
az ad group member add --group "sqladmins-lifecyclehub-dev" --member-id (az ad signed-in-user show --query id --output tsv)
```
Write down the group's object ID (Bicep needs it):
```powershell
az ad group show --group "sqladmins-lifecyclehub-dev" --query id --output tsv
```

## 8. A work account for deployments

If you signed up for Azure with a personal Microsoft account (Outlook, Gmail and so on), you are a *guest* in your own tenant. Microsoft's documentation says personal Microsoft accounts can't deploy the Microsoft Graph Bicep resources, which create the Downstream App's app registration (ADR 0016). So create a work account inside the tenant and deploy with it. It's free and takes a few minutes.

1. Find the tenant's built-in domain (it ends in `.onmicrosoft.com`):
   ```powershell
   az rest --method get --url "https://graph.microsoft.com/v1.0/domains" --query "value[?isInitial].id" --output tsv
   ```
2. Create the user in the portal, so the password never passes through a command line: *Microsoft Entra ID* → *Users* → *New user* → *Create new user*. User principal name `deployer@<that domain>`, display name `Lifecycle Hub Deployer`, auto-generate the password and copy it somewhere safe for the first sign-in.
3. Give it the **Application Administrator** Entra role, which can create app registrations and grant their app roles: *Microsoft Entra ID* → *Roles and administrators* → *Application Administrator* → *Add assignments* → the deployer.
4. Make it **Owner** of the subscription. Owner, not Contributor, because the deployment also creates role assignments for the managed identities:
   ```powershell
   az role assignment create --assignee "deployer@<that domain>" --role Owner --scope "/subscriptions/$(az account show --query id --output tsv)"
   ```
5. Add it to the SQL admin group from step 7, so it can run migrations in T4:
   ```powershell
   az ad group member add --group "sqladmins-lifecyclehub-dev" --member-id (az ad user show --id "deployer@<that domain>" --query id --output tsv)
   ```
6. Sign in as the deployer. The first sign-in asks for a new password and sets up MFA:
   ```powershell
   az logout
   ```
   ```powershell
   az login --tenant <that domain>
   ```
   Check that `az account show --query user.name` shows the deployer.

Your personal account keeps its access, so the portal works as before. Use the deployer for every `az deployment` command.

## 9. Things you do NOT do now

These come later, from Bicep or scripts:

| Item | Created in |
|---|---|
| Resource group and every resource in it | T2 (Bicep). You create only the empty resource group, right before the first deployment |
| Database users for the managed identities | T3/T4 (scripts) |
| Downstream App's app registration and app roles | T2 (Bicep with the Microsoft Graph extension, ADR 0016) |
| Event Grid subscription for `hr-drop` | T7, after the hub is deployed |
| Key Vault | Not planned, unless a secret turns up that managed identity can't replace |
| GitHub OIDC deployment | Phase 3 |

## 10. Rough running cost (check current prices)

While the resource group exists, the fixed cost is mostly the **App Service Basic plan**, about $12 a month in West US 2. The Service Bus Standard base unit is in the 12-month free services after upgrading to pay-as-you-go, which the App Service quota needs (ADR 0021). The SQL databases (free offer), the Flex Consumption function app (monthly free grant), storage and a little logging should cost close to nothing at demo volumes. Check the Azure pricing calculator for your region, and delete the resource group between work sessions if cost matters.

## Done when

- [ ] Subscription active (pay-as-you-go, or a trial you've checked the end date of), MFA on
- [ ] Tenant ID and subscription ID written down
- [ ] `az`, `az bicep`, `sqlcmd` and `func` all print versions
- [ ] `az account show` shows the right subscription
- [ ] Budget with email alerts on the subscription
- [ ] Resource providers registered
- [ ] Region chosen and checked
- [ ] SQL admin group created, you're a member, object ID written down
- [ ] Deployer work account created, Application Administrator, subscription Owner, in the SQL admin group, signed in with `az login`

Then the plan continues with T2: deploy the Bicep as described in the Azure section of `docs/azure/deploy.md`.
