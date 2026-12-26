// Every Azure resource Lifecycle Hub needs in one environment.
// Azure is paused (ADR 0022). T-numbers in these templates are tasks in
// docs/plans/archive/phase-2-azure.md; the code for T4 to T6 was never built.
// Deployed into an existing, empty resource group by the owner; see the
// docs/azure/deploy.md. Each area lives in its own module so the
// pieces can be read and reviewed one at a time.
targetScope = 'resourceGroup'

@description('Environment name, used in every resource name: <type>-lifecyclehub-<env> (AGENTS.md Section 6).')
@allowed(['dev'])
param environmentName string

@description('Azure region for every resource. Must offer Flex Consumption, Python 3.12 and the Azure SQL free offer for this subscription.')
param location string = resourceGroup().location

@description('Added to names that must be unique across all of Azure (storage, SQL, Service Bus), only if the plain name is taken. Lowercase letters and digits.')
@maxLength(4)
param globalNameSuffix string = ''

@description('Object ID of the Entra group that administers the SQL server (Entra-only authentication, no SQL logins).')
@minLength(36)
param sqlAdminGroupObjectId string

@description('Display name of that Entra group.')
param sqlAdminGroupName string

@description('Public IP address of the owner\'s machine, allowed through the SQL firewall for migrations and the HR simulator (ADR 0019). Empty for none.')
param ownerIpAddress string = ''

@description('Monthly budget for the resource group, in the billing currency.')
@minValue(1)
param monthlyBudget int

// The budget API accepts a start date in the past only within the current
// month, so a fixed date would break a fresh rebuild in any later month.
@description('First day of the month the budget starts, yyyy-MM-01. Defaults to the current month.')
param budgetStartDate string = utcNow('yyyy-MM-01')

@description('Who receives budget alerts.')
@minLength(1)
param budgetAlertEmails string[]

@description('NCRONTAB schedule (with seconds) for HR ingest in Azure (ADR 0020).')
param hrIngestSchedule string

@description('NCRONTAB schedule (with seconds) for reconciliation in Azure (ADR 0020).')
param reconciliationSchedule string

@description('App Service plan size for the Downstream App: B1 (Basic, ADR 0014) or F1 (free, no Always On, a daily CPU quota). See ADR 0021.')
@allowed([
  'F1'
  'B1'
])
param appServiceSku string

@description('Region for the Downstream App\'s plan and site only. Defaults to location; set when that region has no App Service quota (ADR 0021).')
param appServiceLocation string = location

var baseName = 'lifecyclehub-${environmentName}'
var tags = {
  project: 'lifecycle-hub'
  environment: environmentName
}

module monitoring 'modules/monitoring.bicep' = {
  name: 'monitoring'
  params: {
    baseName: baseName
    location: location
    tags: tags
  }
}

module storage 'modules/storage.bicep' = {
  name: 'storage'
  params: {
    // Storage account names allow only lowercase letters and digits, 3 to 24 characters.
    accountName: 'st${replace(baseName, '-', '')}${globalNameSuffix}'
    location: location
    tags: tags
  }
}

module serviceBus 'modules/servicebus.bicep' = {
  name: 'servicebus'
  params: {
    namespaceName: 'sb-${baseName}${globalNameSuffix}'
    location: location
    tags: tags
  }
}

module sql 'modules/sql.bicep' = {
  name: 'sql'
  params: {
    serverName: 'sql-${baseName}${globalNameSuffix}'
    location: location
    tags: tags
    adminGroupObjectId: sqlAdminGroupObjectId
    adminGroupName: sqlAdminGroupName
    ownerIpAddress: ownerIpAddress
  }
}

module budget 'modules/budget.bicep' = {
  name: 'budget'
  params: {
    budgetName: 'budget-${baseName}'
    amount: monthlyBudget
    startDate: budgetStartDate
    alertEmails: budgetAlertEmails
  }
}

module appService 'modules/appservice.bicep' = {
  name: 'appservice'
  params: {
    planName: 'asp-${baseName}'
    siteName: 'app-${baseName}${globalNameSuffix}'
    location: appServiceLocation
    tags: tags
    sqlServerFqdn: sql.outputs.serverFqdn
    logAnalyticsWorkspaceId: monitoring.outputs.workspaceId
    sku: appServiceSku
  }
}

module functionApp 'modules/functionapp.bicep' = {
  name: 'functionapp'
  params: {
    planName: 'asp-func-${baseName}'
    siteName: 'func-${baseName}${globalNameSuffix}'
    location: location
    tags: tags
    storageAccountName: storage.outputs.accountName
    blobEndpoint: storage.outputs.blobEndpoint
    deploymentContainerName: storage.outputs.deploymentContainerName
    hrDropContainerName: storage.outputs.hrDropContainerName
    serviceBusFullyQualifiedNamespace: serviceBus.outputs.fullyQualifiedNamespace
    lifecycleTopicName: serviceBus.outputs.topicName
    sqlServerFqdn: sql.outputs.serverFqdn
    appInsightsConnectionString: monitoring.outputs.appInsightsConnectionString
    hrIngestSchedule: hrIngestSchedule
    reconciliationSchedule: reconciliationSchedule
  }
}

module roleAssignments 'modules/roleassignments.bicep' = {
  name: 'roleassignments'
  params: {
    hubPrincipalId: functionApp.outputs.principalId
    storageAccountName: storage.outputs.accountName
    serviceBusNamespaceName: serviceBus.outputs.namespaceName
  }
}

module appRegistration 'modules/appregistration.bicep' = {
  name: 'appregistration'
  params: {
    uniqueName: 'lifecyclehub-app-${environmentName}'
    hubPrincipalId: functionApp.outputs.principalId
  }
}

output appInsightsName string = monitoring.outputs.appInsightsName
output storageAccountName string = storage.outputs.accountName
output serviceBusNamespace string = serviceBus.outputs.fullyQualifiedNamespace
output sqlServerFqdn string = sql.outputs.serverFqdn
output sqlDatabases string[] = sql.outputs.databaseNames
// T4 creates database users named after these apps; T5 and T6 need the URLs
// and the client ID.
output appName string = appService.outputs.siteName
output appUrl string = appService.outputs.url
output hubName string = functionApp.outputs.siteName
output hubUrl string = functionApp.outputs.url
output appClientId string = appRegistration.outputs.clientId
