# ADR 0008: HR change detection by full snapshot diff

**Status:** Accepted
**Date:** 2026-12-09

## In plain language

Each ingest run reads every worker from the HR source (the HR database or the nightly file) and compares it with what the hub last knew. Differences become joiner, mover, leaver or rehire events.

## Context

HR data arrives two ways: the HR database and a nightly file. Both must produce the same events for the same change, and nothing may be missed.

## Options considered

1. **Full snapshot diff:** one code path for both sources, nothing missed, cost grows with headcount.
2. **SQL Server change tracking:** cheaper per run for the database, but the file still needs a diff, so there are two code paths to keep in agreement.
3. **Both.**

## Decision

Option 1. Rules, implemented in `hub/core/change_detection.py`:

* A record whose version is not newer than the hub's is ignored (stale or already seen).
* New worker who is employed: **joiner**. New worker who is already terminated: recorded in the hub with no event.
* Employed to terminated: **leaver**. Terminated to employed: **rehire**. Termination wins over a department change in the same version.
* Employed with a different department or job code: **mover**.
* Any other change (name, manager, active to leave of absence) updates the hub's record with no event.
* A worker missing from a snapshot is **not** treated as a leaver. Leaving is always an explicit HR status, so a partial file cannot terminate people by accident.

## Reasoning

<!-- Draft. Owner to revise in their own words. -->
One code path is easier to make correct and to test. At demo scale the cost of reading every worker is negligible.

## Consequences

* Ingest cost grows linearly with headcount. Change tracking can be added later behind the same diff if needed.
* `TODO(owner):` a worker on leave of absence (`employment_status = leave`) is treated as still employed and keeps access. Confirm or change this policy.
