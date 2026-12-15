// Flex Consumption plan and the Python function app that runs the hub (ADR
// 0015). Every connection uses the app's system-assigned managed identity:
// host storage, the deployment package, SQL and Service Bus (ADR 0018). The
// data-plane roles behind those connections are granted in roleassignments.bicep.
//
// The hub code reads some of these settings only after T5. Until then a
// deployed hub cannot start; T2 creates the resources, T7 deploys the code.

param planName string
param siteName string
param location string
param tags object
param storageAccountName string
param blobEndpoint string
param deploymentContainerName string
param hrDropContainerName string
param serviceBusFullyQualifiedNamespace string
param lifecycleTopicName string
param sqlServerFqdn string
param appInsightsConnectionString string

@description('NCRONTAB schedule (with seconds) for reading the hr database. Rare in Azure, see ADR 0020.')
param hrIngestSchedule string

@description('NCRONTAB schedule (with seconds) for reconciliation. Rare in Azure, see ADR 0020.')
param reconciliationSchedule string

// 512 MB is the smallest instance size. The monthly free grant is measured in
// GB-seconds, so small instances stretch it furthest; raise this if the hub
// runs short of memory.
@allowed([512, 2048, 4096])
param instanceMemoryMB int = 512

// A low cap keeps a runaway loop from scaling into a bill. Per-person ordering
// does not depend on a single instance: the hub checks HR versions (ADR 0006).
param maximumInstanceCount int = 10

var storageSuffix = environment().suffixes.storage

// pyodbc connection strings with no password: ActiveDirectoryMsi signs in as
// the app's system-assigned identity. T3 checks that the ODBC Driver 18 named
// here exists on Flex Consumption (ADR 0015).
var odbcBase = 'Driver={ODBC Driver 18 for SQL Server};Server=tcp:${sqlServerFqdn},1433;Encrypt=yes;TrustServerCertificate=no;Authentication=ActiveDirectoryMsi;'

resource plan 'Microsoft.Web/serverfarms@2025-03-01' = {
  name: planName
  location: location
  tags: tags
  kind: 'functionapp'
  sku: {
    name: 'FC1'
    tier: 'FlexConsumption'
  }
  properties: {
    // Flex Consumption runs only on Linux.
    reserved: true
  }
}

resource site 'Microsoft.Web/sites@2025-03-01' = {
  name: siteName
  location: location
  tags: tags
  kind: 'functionapp,linux'
  identity: {
    type: 'SystemAssigned'
  }
  properties: {
    serverFarmId: plan.id
    httpsOnly: true
    functionAppConfig: {
      deployment: {
        storage: {
          type: 'blobContainer'
          value: '${blobEndpoint}${deploymentContainerName}'
          // The platform reads the package with the app's own identity, so the
          // storage account can keep shared key access off.
          authentication: {
            type: 'SystemAssignedIdentity'
          }
        }
      }
      scaleAndConcurrency: {
        maximumInstanceCount: maximumInstanceCount
        instanceMemoryMB: instanceMemoryMB
      }
      // On Flex Consumption the runtime is set here, not with the
      // FUNCTIONS_WORKER_RUNTIME app setting.
      runtime: {
        name: 'python'
        version: '3.12'
      }
    }
    siteConfig: {
      minTlsVersion: '1.2'
      ftpsState: 'Disabled'
      appSettings: [
        // Host storage through the managed identity instead of a connection
        // string with an account key.
        {
          name: 'AzureWebJobsStorage__accountName'
          value: storageAccountName
        }
        {
          name: 'AzureWebJobsStorage__credential'
          value: 'managedidentity'
        }
        {
          name: 'APPLICATIONINSIGHTS_CONNECTION_STRING'
          value: appInsightsConnectionString
        }
        {
          name: 'HUB_SQL_CONNECTION'
          value: '${odbcBase}Database=hub;'
        }
        {
          name: 'HR_SQL_CONNECTION'
          value: '${odbcBase}Database=hr;'
        }
        // Identity-based Service Bus connection. The plain SERVICEBUS_CONNECTION
        // setting used locally does not exist here; T5 teaches
        // hub/lifecycle/settings.py to accept either.
        {
          name: 'SERVICEBUS_CONNECTION__fullyQualifiedNamespace'
          value: serviceBusFullyQualifiedNamespace
        }
        {
          name: 'LIFECYCLE_TOPIC'
          value: lifecycleTopicName
        }
        // Identity-based connection for the hr-drop Blob trigger, which uses a
        // queue on this connection for poison messages and, with the Event Grid
        // source, for delivery. Flex Consumption supports only the Event Grid
        // source, so the trigger as written locally won't run here: T3 checks
        // how the source is chosen by configuration, and T5 wires it.
        {
          name: 'STORAGE_CONNECTION__blobServiceUri'
          value: 'https://${storageAccountName}.blob.${storageSuffix}'
        }
        {
          name: 'STORAGE_CONNECTION__queueServiceUri'
          value: 'https://${storageAccountName}.queue.${storageSuffix}'
        }
        {
          name: 'HR_DROP_CONTAINER'
          value: hrDropContainerName
        }
        {
          name: 'HR_INGEST_SCHEDULE'
          value: hrIngestSchedule
        }
        {
          name: 'RECONCILIATION_SCHEDULE'
          value: reconciliationSchedule
        }
        // No FAKE_DIRECTORY_PATH: the fake directory is local only, so in Azure
        // directory sync completes each message without doing anything until
        // decision 8 (AGENTS.md Section 9). It is deliberately not disabled: a
        // disabled function leaves its subscription unread, and every event
        // would expire into the directory-sync dead-letter queue.
      ]
    }
  }
}

output siteName string = site.name
output url string = 'https://${site.properties.defaultHostName}'
output principalId string = site.identity.principalId
