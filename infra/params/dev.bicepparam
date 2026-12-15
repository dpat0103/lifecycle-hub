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
