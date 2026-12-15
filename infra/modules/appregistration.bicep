// The Downstream App's Entra app registration, its service principal, the two
// app roles it offers, and the grant of both roles to the hub's managed
// identity (ADR 0016). The app checks these roles on every SCIM and audit call
// (ADR 0017, T6), so no shared secret exists between the hub and the app.
//
// These are Microsoft Graph resources: they live in the tenant, not in the
// resource group. Deleting the resource group leaves them in place, and the
// next deployment reuses them through uniqueName. What-if cannot preview them.

extension microsoftGraphV1

@description('Alternate key for the registration, so redeployments update the same one. Immutable.')
param uniqueName string

@description('Object ID of the hub function app\'s system-assigned identity.')
param hubPrincipalId string

// Fixed role IDs: the same inputs always give the same GUIDs, so a redeployment
// never changes a role and existing grants stay valid (ADR 0016).
var scimProvisionRoleId = guid(uniqueName, 'Scim.Provision')
var auditReadRoleId = guid(uniqueName, 'Audit.Read')

resource application 'Microsoft.Graph/applications@v1.0' = {
  uniqueName: uniqueName
  displayName: uniqueName
  signInAudience: 'AzureADMyOrg'
  api: {
    // v2 tokens have one issuer form, and their audience is the client ID, so
    // no Application ID URI is needed: the hub asks for a token for
    // "<client id>/.default". T6 confirms this with a real token (ADR 0017).
    requestedAccessTokenVersion: 2
  }
  // Roles for applications only: the hub calls the app, people never do.
  appRoles: [
    {
      id: scimProvisionRoleId
      value: 'Scim.Provision'
      displayName: 'Provision users through SCIM'
      description: 'Create, update and deactivate users and their roles through the SCIM endpoint.'
      allowedMemberTypes: ['Application']
      isEnabled: true
    }
    {
      id: auditReadRoleId
      value: 'Audit.Read'
      displayName: 'Read the audit history'
      description: 'Read who held which role, and when, from the audit API.'
      allowedMemberTypes: ['Application']
      isEnabled: true
    }
  ]
}

// The registration's identity in this tenant. Tokens are issued for it and
// role grants point at it.
resource servicePrincipal 'Microsoft.Graph/servicePrincipals@v1.0' = {
  appId: application.appId
}

// The hub provisions app accounts.
resource hubScimProvision 'Microsoft.Graph/appRoleAssignedTo@v1.0' = {
  appRoleId: scimProvisionRoleId
  principalId: hubPrincipalId
  resourceId: servicePrincipal.id
}

// The hub's role-holders report reads the app's audit API
// (hub/lifecycle/app_audit.py).
resource hubAuditRead 'Microsoft.Graph/appRoleAssignedTo@v1.0' = {
  appRoleId: auditReadRoleId
  principalId: hubPrincipalId
  resourceId: servicePrincipal.id
}

output clientId string = application.appId
