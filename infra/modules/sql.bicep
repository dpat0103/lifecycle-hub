// Azure SQL logical server with the hr, hub and app databases, one per system
// (ADR 0003). Entra-only authentication: there is no SQL login or password, and
// the admin is an Entra group (ADR 0018). Database users for the hub's and the
// app's managed identities are created by scripts in T4, not here.

param serverName string
param location string
param tags object
param adminGroupObjectId string
param adminGroupName string
param ownerIpAddress string

@description('Database names. They match the local databases, so the migrations in db/ apply unchanged.')
param databaseNames string[] = [
  'hr'
  'hub'
  'app'
]

resource server 'Microsoft.Sql/servers@2025-01-01' = {
  name: serverName
  location: location
  tags: tags
  properties: {
    minimalTlsVersion: '1.2'
    // Public endpoint with Entra-only authentication (ADR 0018).
    publicNetworkAccess: 'Enabled'
    // Needed to create a server without a SQL admin login. Azure applies this
    // block only when the server is created, so the two child resources below
    // keep the admin and Entra-only setting in step on later deployments.
    administrators: {
      administratorType: 'ActiveDirectory'
      azureADOnlyAuthentication: true
      principalType: 'Group'
      login: adminGroupName
      sid: adminGroupObjectId
      tenantId: tenant().tenantId
    }
  }
}

resource entraAdmin 'Microsoft.Sql/servers/administrators@2025-01-01' = {
  parent: server
  name: 'ActiveDirectory'
  properties: {
    administratorType: 'ActiveDirectory'
    login: adminGroupName
    sid: adminGroupObjectId
    tenantId: tenant().tenantId
  }
}

resource entraOnly 'Microsoft.Sql/servers/azureADOnlyAuthentications@2025-01-01' = {
  parent: server
  name: 'Default'
  properties: {
    azureADOnlyAuthentication: true
  }
  // The admin must exist before Entra-only authentication can be confirmed.
  dependsOn: [entraAdmin]
}

// The start and end address 0.0.0.0 is Azure's special rule for "allow Azure
// services". Flex Consumption has no fixed outbound IP addresses, so the hub
// cannot be allowed by address (ADR 0018). Entra authentication is the gate.
resource allowAzureServices 'Microsoft.Sql/servers/firewallRules@2025-01-01' = {
  parent: server
  name: 'AllowAllWindowsAzureIps'
  properties: {
    startIpAddress: '0.0.0.0'
    endIpAddress: '0.0.0.0'
  }
}

// The owner's machine runs migrations (T4) and the HR simulator (ADR 0019).
resource allowOwner 'Microsoft.Sql/servers/firewallRules@2025-01-01' = if (!empty(ownerIpAddress)) {
  parent: server
  name: 'AllowOwner'
  properties: {
    startIpAddress: ownerIpAddress
    endIpAddress: ownerIpAddress
  }
}

resource databases 'Microsoft.Sql/servers/databases@2025-01-01' = [
  for name in databaseNames: {
    parent: server
    name: name
    location: location
    tags: tags
    // General Purpose serverless, the SKU the free offer uses.
    sku: {
      name: 'GP_S_Gen5'
      tier: 'GeneralPurpose'
      family: 'Gen5'
      capacity: 2
    }
    properties: {
      // Azure SQL free offer: each database gets a monthly allowance of
      // compute and 32 GB of storage. When the allowance runs out the database
      // pauses until next month instead of billing; the docs say this choice
      // can't be switched back once changed to billing. The docs also say a
      // free database auto-pauses after a fixed 15 minutes without activity
      // (https://learn.microsoft.com/azure/azure-sql/database/free-offer,
      // read 2026-12-14), which is why the hub's timers run rarely in Azure.
      useFreeLimit: true
      freeLimitExhaustionBehavior: 'AutoPause'
      maxSizeBytes: 34359738368
      // Locally redundant backups: the cheapest option, and the data is synthetic.
      requestedBackupStorageRedundancy: 'Local'
      zoneRedundant: false
    }
  }
]

output serverName string = server.name
output serverFqdn string = server.properties.fullyQualifiedDomainName
output databaseNames string[] = [for (name, i) in databaseNames: databases[i].name]
