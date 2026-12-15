// Parameters for the dev environment. Values that are specific to the owner's
// tenant or machine are read from environment variables when the deployment
// runs, so they never enter the repository. docs/runbook.md lists them. The
// required ones have no default, so a deployment stops before it starts if one
// is missing; the owner's IP is optional.
using '../main.bicep'

param environmentName = 'dev'

// The subscription can create Azure SQL servers only in some regions; centralus
// also offers Flex Consumption with Python 3.12 (checked 2026-12-14).
param location = 'centralus'

// Set only if a deployment reports that a storage, SQL or Service Bus name is taken.
param globalNameSuffix = ''

param sqlAdminGroupName = 'sqladmins-lifecyclehub-dev'
param sqlAdminGroupObjectId = readEnvironmentVariable('LIFECYCLEHUB_SQL_ADMIN_GROUP_ID')
param ownerIpAddress = readEnvironmentVariable('LIFECYCLEHUB_OWNER_IP', '')

param monthlyBudget = 30
param budgetAlertEmails = [
  readEnvironmentVariable('LIFECYCLEHUB_BUDGET_EMAIL')
]

// Once a day, ingest at 02:00 UTC and reconciliation half an hour later. Every
// run wakes the serverless databases, which then stay awake for at least 15
// minutes on the free offer's allowance. During demos, run them on demand with
// the hub's ingest and reconcile endpoints (ADR 0020).
param hrIngestSchedule = '0 0 2 * * *'
param reconciliationSchedule = '0 30 2 * * *'

// The trial subscription has no B1 quota, so dev runs the Downstream App on the
// free F1 tier: no Always On, so a cold start after 20 idle minutes, and a
// 60 CPU-minute daily quota (ADR 0021). B1 needs only this line changed.
param appServiceSku = 'F1'
