// Linux App Service plan (Basic) and the web app that hosts the C# Downstream
// App (ADR 0014). The app reaches its SQL database with its own system-assigned
// managed identity, so no password appears in any setting (ADR 0018). Its
// database user is created by a script in T4, and Entra token validation for
// SCIM and audit calls arrives in T6 (ADR 0017).

param planName string
param siteName string
param location string
param tags object
param sqlServerFqdn string
param logAnalyticsWorkspaceId string

resource plan 'Microsoft.Web/serverfarms@2025-03-01' = {
  name: planName
  location: location
  tags: tags
  kind: 'linux'
  sku: {
    name: 'B1'
    tier: 'Basic'
  }
  properties: {
    // Required for a Linux plan.
    reserved: true
  }
}

resource site 'Microsoft.Web/sites@2025-03-01' = {
  name: siteName
  location: location
  tags: tags
  kind: 'app,linux'
  identity: {
    type: 'SystemAssigned'
  }
  properties: {
    serverFarmId: plan.id
    httpsOnly: true
    siteConfig: {
      linuxFxVersion: 'DOTNETCORE|10.0'
      // Off by default. Without it the app unloads when idle and the first
      // SCIM call after a quiet spell waits for a cold start (ADR 0014).
      alwaysOn: true
      minTlsVersion: '1.2'
      ftpsState: 'Disabled'
      appSettings: [
        {
          // Production keeps the development-only SCIM token switched off
          // (ADR 0011): the app refuses that mode outside Development.
          name: 'ASPNETCORE_ENVIRONMENT'
          value: 'Production'
        }
        {
          // Read by GetConnectionString("App"). Authentication=Active Directory
          // Managed Identity makes Microsoft.Data.SqlClient sign in as the web
          // app's system-assigned identity. T6 confirms the SqlClient version in
          // the app supports it without an extra package.
          name: 'ConnectionStrings__App'
          value: 'Server=tcp:${sqlServerFqdn},1433;Database=app;Authentication=Active Directory Managed Identity;Encrypt=True;TrustServerCertificate=False;'
        }
      ]
    }
  }
}

// Sends the app's console output and HTTP logs to Log Analytics. Phase 2 relies
// on this built-in logging instead of an Application Insights SDK in the app;
// the log lines already carry the correlation ID (phase-2-azure.md, out of scope).
// 2021-05-01-preview is the newest version Azure offers for this type, so the
// linter's age warning on it has no fix.
resource diagnostics 'Microsoft.Insights/diagnosticSettings@2021-05-01-preview' = {
  name: 'to-log-analytics'
  scope: site
  properties: {
    workspaceId: logAnalyticsWorkspaceId
    logs: [
      {
        category: 'AppServiceConsoleLogs'
        enabled: true
      }
      {
        category: 'AppServiceHTTPLogs'
        enabled: true
      }
    ]
  }
}

output siteName string = site.name
output url string = 'https://${site.properties.defaultHostName}'
output principalId string = site.identity.principalId
