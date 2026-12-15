# ADR 0020: The hub's timers run once a day in Azure, and on demand during demos

**Status:** Accepted
**Date:** 2026-12-14

## In plain language

In Azure, the hub checks the HR database and runs reconciliation once a day instead of every few seconds or minutes. Each check wakes the databases, and keeping them awake would use up the free database allowance in days. During a demo, the owner starts a check on demand instead.

## Context

Locally, HR ingest runs every 30 seconds and reconciliation every 15 minutes. In Azure the three databases use the Azure SQL free offer on serverless (`infra/modules/sql.bicep`). Every query wakes a paused database, which then stays awake for at least 15 minutes and spends the monthly free allowance while awake. When the allowance runs out, the database pauses until next month (`freeLimitExhaustionBehavior: AutoPause`), which would stop the system for the rest of the month. A timer that runs more often than every 15 minutes keeps the databases awake around the clock.

The hub already has endpoints that run ingest and reconciliation on demand (`POST /api/ingest/run` and `POST /api/reconciliation/run`, behind a function key in Azure).

## Options considered

1. **Frequent timers, as locally:** a joiner shows up within seconds with no extra step. Keeps the databases awake all the time and exhausts the free allowance early in the month.
2. **Once a day, plus on demand:** ingest at 02:00 UTC and reconciliation at 02:30 UTC, and the on-demand endpoints during demos and testing. The databases sleep most of the day. A joiner made in HR is picked up at the next daily run unless ingest is started by hand.
3. **Timers off in Azure:** everything on demand. Simplest on cost, but nothing catches drift if nobody runs reconciliation.

## Decision

Option 2. The schedules are parameters in `infra/params/dev.bicepparam`, so they can change without code.

## Reasoning

<!-- Draft. Owner to revise in their own words. -->
The free offer is what keeps the databases free, and losing them for the rest of a month would be worse than one extra step in a demo. A daily run still shows that ingest and reconciliation work unattended.

## Consequences

* Demo scenario 1 ("within seconds") in Azure means: hire in HR, then start ingest on demand. T8 measures the time from there.
* A daily run missed during a deployment or restart is not caught up (the timers don't use the schedule monitor). The next day's run, or an on-demand run, covers it.
* Anything else that queries SQL on a schedule, such as an uptime probe on `/api/health`, would wake the databases too. Avoid adding one without checking this.
* Check the free offer's current monthly allowance in the Azure SQL documentation before relying on these numbers; Microsoft can change it.
* Related Phase 2 settings chosen at the same time, recorded in the Bicep comments: Service Bus messages live for one day in Azure instead of one hour, the hub runs on 512 MB instances capped at 10, and Application Insights uses its connection string until Phase 3.
