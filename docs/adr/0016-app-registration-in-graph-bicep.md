# ADR 0016: The Downstream App's Entra app registration is declared in Bicep

**Status:** Accepted
**Date:** 2026-12-12

## In plain language

The Downstream App's identity in Microsoft Entra ID (its app registration, the two permissions it offers, and the grant of those permissions to the hub) is written in Bicep next to the rest of the infrastructure. Every deployment creates or updates it and grants the hub its permissions, with no manual steps to forget.

## Context

ADR 0005 has the hub call the app with Entra tokens. That needs an app registration for the app, exposing the app roles `Scim.Provision` and `Audit.Read`, and both roles granted to the hub's managed identity. ADR 0005 assumed a one-time bootstrap step done by the owner. But the hub uses a system-assigned identity (ADR 0015), which is recreated every time the environment is rebuilt, so the role grant can't be a one-time step. AGENTS.md Section 3 also requires all infrastructure to be in Bicep, and demo scenario 10 rebuilds the environment from Bicep.

## Options considered

1. **Microsoft Graph Bicep extension:** generally available since July 2025 according to Microsoft's announcement (Graph Bicep types v1.0, Bicep 0.36.1 or later; see the Microsoft Graph Bicep documentation, "What's new"). The registration (`Microsoft.Graph/applications`), its service principal (`Microsoft.Graph/servicePrincipals`) and the role grants (`Microsoft.Graph/appRoleAssignedTo`) are Bicep resources. A rebuild re-grants automatically. Weakness: whoever deploys needs Entra rights to create app registrations and grant app roles.
2. **Bootstrap script with `az ad` commands:** matches ADR 0005 as written and is easy to read line by line. Weaknesses: it lives outside Bicep, and the role grant has to rerun after every rebuild, so it becomes a post-deploy step that is easy to forget.

## Decision

Option 1. The app registration, its service principal, the `Scim.Provision` and `Audit.Read` app roles (for applications, not users), and both grants to the hub's managed identity are declared in Bicep. The registration requests v2 access tokens (`requestedAccessTokenVersion: 2`), so the token issuer has one predictable form for ADR 0017. Its `uniqueName` (the key that makes redeployments update the same registration) and its display name include the environment, for example `lifecyclehub-app-dev`. The app role IDs are fixed GUIDs, generated with `guid()` from fixed inputs, so redeployments never change them and existing grants stay valid.

## Reasoning

<!-- Draft. Owner to revise in their own words. -->
The grant has to happen on every rebuild, so it belongs in the deployment, not in a checklist. Keeping it in Bicep keeps the hard rule and makes scenario 10 a single deployment.

## Consequences

* Amends ADR 0005: the app registration is no longer a manual bootstrap step.
* The owner deploys with their own Entra rights. Global Administrator works, but least privilege (AGENTS.md Section 3) suggests a narrower role, such as Application Administrator or Cloud Application Administrator. Verify which role is enough to grant app roles to a managed identity. In Phase 3, GitHub Actions with OIDC would need Microsoft Graph application permissions to manage the registration. Those are powerful, so revisit then, for example by keeping the Graph resources in a separate deployment the owner runs.
* `bicepconfig.json` declares the Microsoft Graph extension, and CI's `az bicep build` needs a Bicep version that supports it.
* App registrations live in the tenant, not in the resource group. Deleting the resource group leaves the registration and its service principal behind. The runbook's teardown must remove them, or say they are reused on the next deployment.
* The Graph resources and `bicepconfig.json` belong to Phase 2 task T2, with the rest of the Bicep.
* With v2 tokens the audience is the client ID, so the hub can request a token for the client ID and an identifier URI (Application ID URI) may not be needed. Setting `api://<client id>` on the same resource is also a self-reference in Bicep. Verify in T2 whether one is needed, and which formats the tenant accepts.
* Update, 2026-12-14 (T2): no identifier URI is set. The hub requests a token for `<client id>/.default`, and v2 tokens carry the client ID as their audience. T6 confirms this with a real token from the hub's managed identity.
