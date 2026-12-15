// Log Analytics workspace and the Application Insights resource that the hub
// and the Downstream App send logs to. Log lines already carry the correlation
// ID, so one query follows a change end to end (AGENTS.md Section 8).

param baseName string
param location string
param tags object

resource workspace 'Microsoft.OperationalInsights/workspaces@2025-07-01' = {
  name: 'log-${baseName}'
  location: location
  tags: tags
  properties: {
    sku: {
      name: 'PerGB2018'
    }
    retentionInDays: 30
    workspaceCapping: {
      // Ingestion stops for the day at this cap. Demo volumes are tiny, so
      // reaching it means something is logging in a loop, and the cap keeps
      // that from becoming a bill.
      dailyQuotaGb: 1
    }
  }
}

resource appInsights 'Microsoft.Insights/components@2020-02-02' = {
  name: 'appi-${baseName}'
  location: location
  tags: tags
  kind: 'web'
  properties: {
    Application_Type: 'web'
    WorkspaceResourceId: workspace.id
  }
}

output appInsightsName string = appInsights.name
output appInsightsId string = appInsights.id
// Not a secret: it lets a client send telemetry but not read any (phase-2-azure.md).
output appInsightsConnectionString string = appInsights.properties.ConnectionString
output workspaceId string = workspace.id
