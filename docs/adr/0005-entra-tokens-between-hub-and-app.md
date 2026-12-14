# ADR 0005: Entra ID tokens between the hub and the app

**Status:** Proposed (owner to review and accept)
**Date:** 2026-12-09

## In plain language

When the hub calls the business app in Azure, it proves who it is with a short-lived token issued by Microsoft Entra ID, not with a password or shared key stored somewhere. The app only accepts tokens that carry a specific permission granted to the hub.

## Context

The SCIM endpoint can create, change and deactivate accounts, so it must only accept calls from the hub. Common approaches are a shared bearer secret or tokens issued by an identity provider.

## Options considered

1. **Shared bearer secret:** simple, but it is a long-lived secret that must be stored, rotated and protected.
2. **Entra ID tokens from the hub's managed identity:** no stored secret, short-lived tokens, and access granted through an app role that can be audited and revoked.

## Decision

Option 2 in Azure. The app exposes an app role such as `Scim.Provision`, granted only to the hub's managed identity, and validates the token on every request. How the app authenticates the hub during local development is a separate open decision (AGENTS.md Section 9, item 12).

## Reasoning

<!-- Draft. Owner to revise in their own words. -->
Removing stored secrets removes a whole class of risk. Granting access through an app role also makes it explicit and reviewable which identity can provision accounts.

## Consequences

* Requires Entra ID app registration setup. Amended by ADR 0016: the registration and its role grants are declared in Bicep, not done as a manual bootstrap step.
* Local development needs a separate, development-only approach that cannot be enabled in Azure.
