# ADR 0021: The dev Downstream App runs on the Free App Service tier

**Status:** Accepted
**Date:** 2026-12-14

## In plain language

The first deployment failed because the trial subscription can't create a Basic (B1) App Service plan. Instead of asking Azure for more quota, dev runs the C# app on the Free (F1) tier. The app is free but goes to sleep after 20 quiet minutes, so the first call after a break is slow. Basic stays one setting away.

## Context

ADR 0014 chose a Linux App Service plan on the Basic tier with Always On. The owner's first deployment of T2, on 2026-12-14, failed on the App Service plan with `SubscriptionIsOverQuotaForSku` and "Current Limit (B1 App Service instances): 0". The subscription is a trial with $200 of credit until 2027-01-11, and the final demo is on 2027-01-06. A quota increase means a support request with an uncertain wait, during a phase due on Dec 20.

Microsoft Learn's App Service limits for the Free tier (checked 2026-12-14): no Always On, 60 CPU minutes a day and 3 CPU minutes per 5 minutes, 1 GB of memory and 1 GB of storage. An app that goes over a CPU quota is stopped and answers HTTP 403 until the quota resets (the daily one at midnight UTC). Without Always On, an app unloads after 20 minutes without requests.

## Options considered

1. **Request B1 quota:** keeps ADR 0014 as it is. Weakness: a support request with an unknown wait, and B1 draws on the trial credit while the resource group exists.
2. **F1 for dev, B1 kept as an option:** a Bicep parameter chooses the size, and dev sets F1. Free, and the deployment can go ahead today. Weaknesses: cold starts, a daily CPU quota, no Always On.

## Decision

Option 2. `infra/main.bicep` takes `appServiceSku` (`F1` or `B1`), `infra/params/dev.bicepparam` sets `F1`, and the web app sets Always On only when the plan isn't F1, because F1 rejects it.

## Reasoning

<!-- Draft. Owner to revise in their own words. -->
The trial has no B1 quota, and the demo is close enough that waiting on a quota request is a bigger risk than a cold start. F1 is enough for a demo's traffic, and switching back to B1 is a one-line change if quota appears.

## Consequences

* The first SCIM call after 20 quiet minutes waits for the app to start. The hub's SCIM timeout is 10 seconds, so that first call may time out; Service Bus redelivers the message and the retry succeeds once the app is up. Before a demo, open the app's URL to wake it (`docs/runbook.md`).
* If the app uses its 60 CPU minutes in a day, it answers 403 until midnight UTC. Provisioning then fails and retries like scenario 4 (app down) until the messages dead-letter. Demo traffic should stay far below this; watch for 403s in the app's HTTP logs.
* ADR 0014's consequence "the Bicep must set `alwaysOn: true`" now holds only for B1.
* The App Service plan no longer has an idle cost in dev.
* Not yet confirmed on F1: that the system-assigned managed identity and the diagnostic settings work. Microsoft Learn doesn't list either as limited to paid tiers. T6 proves the managed identity when the app first reaches SQL.
