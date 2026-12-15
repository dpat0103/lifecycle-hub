// Azure data-plane roles for the hub's managed identity (AGENTS.md Section 3,
// least privilege). Each grant says why the hub needs it. SQL access is not an
// Azure role: T4 creates contained database users instead. The Downstream App's
// identity needs no Azure role at all, only its database user.

param hubPrincipalId string
param storageAccountName string
param serviceBusNamespaceName string

// Built-in role definition IDs, the same in every tenant
// (az role definition list --name "<role>", checked 2026-12-14).
var roles = {
  storageBlobDataOwner: 'b7e6dc6d-f1e8-4753-8033-0f276bb0955b'
  storageQueueDataContributor: '974c5e8b-45b9-4653-ba55-5f855dd0fb88'
  storageTableDataContributor: '0a9a7e1f-b9d0-4cc4-a60d-0319b160aaa3'
  serviceBusDataSender: '69a216fc-b8fb-44d8-bc22-1f3c2cd27a39'
  serviceBusDataReceiver: '4f6d3b9b-027b-4f4c-9142-0e5a2a2247e0'
}

resource storage 'Microsoft.Storage/storageAccounts@2025-06-01' existing = {
  name: storageAccountName
}

resource serviceBus 'Microsoft.ServiceBus/namespaces@2026-01-01' existing = {
  name: serviceBusNamespaceName
}

var storageGrants = [
  // The Functions host keeps its locks and keys in blobs (Microsoft documents
  // Owner as the minimum for AzureWebJobsStorage). The same role lets the
  // platform read the deployment package and the hub read hr-drop files.
  roles.storageBlobDataOwner
  // The hr-drop Blob trigger uses queues for poison messages and for Event
  // Grid delivery.
  roles.storageQueueDataContributor
  // The Functions host writes diagnostic events to tables.
  roles.storageTableDataContributor
]

resource storageAssignments 'Microsoft.Authorization/roleAssignments@2022-04-01' = [
  for roleId in storageGrants: {
    name: guid(storage.id, hubPrincipalId, roleId)
    scope: storage
    properties: {
      roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roleId)
      principalId: hubPrincipalId
      principalType: 'ServicePrincipal'
    }
  }
]

// Scoped to the namespace, not the topic: Microsoft's Functions documentation
// on identity-based connections (manage-connections, "Grant permission to the
// identity") says a topic trigger's role must cover its subscription, and a
// topic-only grant gives an error.
var serviceBusGrants = [
  // HR ingest publishes lifecycle events, and the console resends dead letters.
  roles.serviceBusDataSender
  // The provisioner, audit writer and directory sync triggers read their
  // subscriptions, and the console reads the dead-letter queues.
  roles.serviceBusDataReceiver
]

resource serviceBusAssignments 'Microsoft.Authorization/roleAssignments@2022-04-01' = [
  for roleId in serviceBusGrants: {
    name: guid(serviceBus.id, hubPrincipalId, roleId)
    scope: serviceBus
    properties: {
      roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roleId)
      principalId: hubPrincipalId
      principalType: 'ServicePrincipal'
    }
  }
]
