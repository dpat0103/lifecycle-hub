// One storage account for the hub: the Functions host's own storage, the
// container Flex Consumption deploys the hub's package from, and the hr-drop
// container for nightly HR files. Shared key access is off, so only Entra
// identities with a data role can read or write (ADR 0018).

param accountName string
param location string
param tags object

resource account 'Microsoft.Storage/storageAccounts@2025-06-01' = {
  name: accountName
  location: location
  tags: tags
  kind: 'StorageV2'
  sku: {
    name: 'Standard_LRS'
  }
  properties: {
    // Identity-based access only. The Functions host supports this through
    // AzureWebJobsStorage__accountName, and Flex Consumption deploys with the
    // app's managed identity, so no account key is ever needed.
    allowSharedKeyAccess: false
    defaultToOAuthAuthentication: true
    allowBlobPublicAccess: false
    minimumTlsVersion: 'TLS1_2'
    supportsHttpsTrafficOnly: true
  }
}

resource blobService 'Microsoft.Storage/storageAccounts/blobServices@2025-06-01' = {
  parent: account
  name: 'default'
}

// Flex Consumption reads the hub's deployment package from here.
resource deploymentContainer 'Microsoft.Storage/storageAccounts/blobServices/containers@2025-06-01' = {
  parent: blobService
  name: 'hub-deployment'
}

// Nightly HR files land here (AGENTS.md Section 4). Same name as the local
// HR_DROP_CONTAINER setting.
resource hrDropContainer 'Microsoft.Storage/storageAccounts/blobServices/containers@2025-06-01' = {
  parent: blobService
  name: 'hr-drop'
}

output accountName string = account.name
output accountId string = account.id
output blobEndpoint string = account.properties.primaryEndpoints.blob
output deploymentContainerName string = deploymentContainer.name
output hrDropContainerName string = hrDropContainer.name
