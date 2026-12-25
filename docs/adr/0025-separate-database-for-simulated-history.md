# ADR 0025: Keep simulated history in its own database

**Status:** Accepted
**Date:** 2026-12-24

## In plain language

The report needs about a year of history to show trends, and the local system only has what happened since it was last reset. A generator creates that history. It writes to a separate database, `hub_demo`, so made-up history never mixes with what the running system really did.

## Context

Reconciliation compares every system and closes findings it can no longer see. If simulated findings sat in the working `hub` database, the next run would close them, because the accounts they describe do not exist in the app.

## Options considered

1. **The working `hub` database:** one database to know about, but the next reconciliation run would change the simulated findings, and real and simulated rows could not be told apart.
2. **A separate `hub_demo` database with the same schema:** history stays as generated. Costs one more database and a setting that says which one the report reads.
3. **Files imported straight into Power BI:** no database, but the report would not prove that it works on the hub's own tables.

## Decision

Option 2. `scripts/demo-history.ps1` creates `hub_demo` with the normal migrations and fills it. The generator refuses any database whose name does not end in `_demo` or `_test`. The report has a `Database` parameter: `hub_demo` by default, `hub` for the working system.

## Reasoning

The generated history has to stay as it was generated, or the report's numbers cannot be checked. Using the same migrations means the same views and the same report work on both databases.

## Consequences

* The same seed and end date give the same rows, so numbers and screenshots can be reproduced.
* The hub never runs against `hub_demo`, so nothing in it changes until the command runs again.
* A reset deletes the container's data, so the command has to be run again after one.
* A new hub table that the report needs also needs simulated rows.
