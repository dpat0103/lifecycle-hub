# ADR 0002: The hub calls the app's SCIM endpoint directly

**Status:** Proposed (owner to review and accept)
**Date:** 2026-12-09

## In plain language

Microsoft Entra ID has a built-in feature that can create and remove accounts in other apps. We are not using it. Our own hub calls the app directly, so the integration logic is ours, visible and testable.

## Context

Entra ID's automatic provisioning service can push users to any app with a SCIM endpoint. Microsoft's documentation states that provisioning to SCIM-enabled apps requires Microsoft Entra ID P1 licenses.

## Options considered

1. **Entra ID provisioning service:** less code, but needs P1 licensing, gives limited control over ordering, retries and auditing, and hides the logic this project is meant to show.
2. **Hub calls SCIM directly:** more code, full control, no extra licensing.

## Decision

Option 2.

## Reasoning

<!-- Draft. Owner to revise in their own words. -->
The purpose of the project is to show how lifecycle changes are integrated reliably: ordering, idempotency, retries, reconciliation and audit. A managed service would do those things out of sight. Avoiding a license dependency also keeps the project reproducible.

## Consequences

* The hub owns retry, ordering and failure handling, which must be built and tested carefully.
* In a real enterprise, the built-in service could be a valid choice for simple apps. This is a deliberate choice for this system, not a claim that the built-in service is wrong.
