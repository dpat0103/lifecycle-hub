# ADR 0004: Temporal tables for audit history

**Status:** Proposed (owner to review and accept)
**Date:** 2026-12-09

## In plain language

The database automatically keeps every previous version of important records, with the time each version was valid. That lets us answer questions like "who had this access on a given date" without building our own history tracking.

## Context

The system must be able to prove the history behind every access change. Options range from writing history rows in application code to using a database feature built for this.

## Options considered

1. **Application-written history tables:** flexible, but easy to forget on one code path, which leaves gaps.
2. **Change hashing with snapshot tables:** works, but requires custom logic to reconstruct state at a point in time.
3. **SQL Server system-versioned temporal tables:** the database records every change automatically, and `FOR SYSTEM_TIME` queries return the state at any moment.

## Decision

Option 3 for tables whose history matters: HR workers, hub people, role mapping rules, and app users and roles.

## Reasoning

<!-- Draft. Owner to revise in their own words. -->
History is captured by the database on every change, so no code path can skip it. Point-in-time questions become simple queries.

## Consequences

* Schemas and migrations must declare the period columns and history tables correctly.
* History tables grow over time. A retention approach may be needed later.
* Temporal history shows what changed and when. The hub's own event and operation tables record why and through which path.
