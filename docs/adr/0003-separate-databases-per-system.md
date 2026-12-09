# ADR 0003: Separate databases for HR, hub and app

**Status:** Proposed (owner to review and accept)
**Date:** 2026-12-09

## In plain language

The simulated HR system, the hub and the business app each keep their own database, the way separate real systems do. None of them reads another system's database directly.

## Context

In a real company, the HR platform, an integration layer and each business application are separate systems owned by different teams. If the demo let them share one database, the integration problem would disappear and the project would prove nothing.

## Options considered

1. **One shared database:** simpler, but unrealistic and lets components cheat.
2. **Separate databases on one Azure SQL logical server:** realistic boundaries at modest cost.
3. **Separate servers:** most isolated, more cost and setup than the project needs.

## Decision

Option 2. Three databases, `hr`, `hub` and `app`, on one logical server.

## Reasoning

<!-- Draft. Owner to revise in their own words. -->
Each system must only learn about the others through its interfaces: the HR data and file feed, Service Bus events and the SCIM API. That keeps the boundaries honest while keeping cost and setup reasonable.

## Consequences

* No cross-database queries. Reconciliation reads each system through its interface.
* Three schemas and three sets of migrations to maintain.
