# ADR 0015: Flex Consumption plan hosts the Python hub

**Status:** Accepted
**Date:** 2026-12-12

## In plain language

In Azure, the Python hub runs on Azure Functions' Flex Consumption plan. It starts when there is work and is billed per execution. Microsoft recommends this plan for new serverless function apps, and it connects to Service Bus, Storage and SQL with managed identity, so no passwords or keys are stored.

## Context

The hub is an Azure Functions app (Python 3.12, v2 programming model) with timer, Service Bus topic, Blob and HTTP triggers. It needs managed identity connections to Service Bus, Storage and Azure SQL, and an Entra token to call the Downstream App (ADR 0005). Its workload is small and bursty: a timer every 30 seconds, a handful of events per HR change, and reconciliation every 15 minutes.

## Options considered

1. **Flex Consumption:** Linux only, serverless, pay per execution, with a monthly free grant per subscription. Supports identity-based connections for triggers and the host's storage. Weaknesses: cold starts, Bicep that differs from older examples (`functionAppConfig`, a deployment storage container), not available in every region, no custom containers, and the Blob trigger supports only the Event Grid source.
2. **Share the Downstream App's App Service plan (Dedicated):** one fixed bill, no cold starts, custom containers possible. Weaknesses: fixed capacity, no serverless scaling, and it ties the two systems to one host.
3. **Linux Consumption (legacy):** retires on September 30, 2028 and gets no new features. Rejected.

## Decision

Option 1: a Flex Consumption plan with one Python function app, using a system-assigned managed identity.

## Reasoning

<!-- Draft. Owner to revise in their own words. -->
Flex Consumption is the plan Microsoft is investing in. It keeps the hub serverless and cheap, and it supports identity-based connections everywhere the hub needs them. The two weaknesses that matter here (the ODBC driver and the Blob trigger) are checked first in Phase 2, and if either fails there is a clear fallback.

## Consequences

* **Risk to verify first: the SQL Server ODBC driver.** The hub uses `pyodbc`, which needs Microsoft's ODBC driver in the runtime image. Flex Consumption doesn't run custom containers, so the driver can't be installed ourselves. Phase 2 begins by deploying the hub and checking `pyodbc.drivers()` and a managed identity connection. If Driver 18 is missing: use Driver 17 if it is present, try the `mssql-python` driver (a new dependency, owner to approve), or move the hub onto the App Service plan (option 2).
  * **Checked 2026-12-14 (T3): passed.** A throwaway probe deployed to `func-lifecyclehub-dev` (branch `test/31-flex-probe`, not merged) found `pyodbc.drivers()` returns `ODBC Driver 18 for SQL Server`, and the hub's system-assigned identity, with a database user created by `CREATE USER [func-lifecyclehub-dev] FROM EXTERNAL PROVIDER`, ran `SELECT 1` against `hub` and was signed in as `func-lifecyclehub-dev`. The connection string is the one the Bicep sets: Driver 18, `Authentication=ActiveDirectoryMsi`. None of the fallbacks are needed.
* **The Blob trigger must use the Event Grid source in Azure.** Polling Blob triggers aren't supported on Flex Consumption. Locally, Azurite has no Event Grid, so the trigger source has to be configurable, or the file drop waits until Phase 3. Phase 2 task T3 checks whether the source can be chosen by configuration, and T5 decides based on that result. The Event Grid subscription can only be created after the hub is deployed.
  * **Checked 2026-12-14 (T3): the source can be chosen by configuration.** The Blob trigger's `source` can't come from a `%SETTING%` expression: in the Storage Blobs extension, `Source` is a plain enum property, and only text properties such as `path` and `connection` resolve app settings. But in the Python v2 model the decorators run when the worker imports `function_app.py`, and the probe showed app settings are already environment variables then: a trigger declared with `source=EventGrid if <Azure-only setting> else LogsAndContainerScan` registered as `EventGrid` in Azure (read back with `az functionapp function show`) and as `LogsAndContainerScan` locally. So the switch stays configuration-only (AGENTS.md Section 14), and T5 can keep the file drop. T5 should give the choice its own app setting rather than inferring it from another one.
* Connections use identity-based settings (for example `SERVICEBUS_CONNECTION__fullyQualifiedNamespace`), so the hub's own Service Bus clients need a managed identity path as well as the local connection string path.
* Cold starts can delay the first event after an idle period. The joiner target of "within seconds" (AGENTS.md Section 12) must be measured in Azure. "Always ready" instances can fix this, but they cost extra and have no free grant.
* A frequent HR ingest timer keeps the hub warm, but it also queries SQL around the clock, so serverless databases never auto-pause. Azure needs a slower schedule than the local 30 seconds, chosen with the Azure SQL free offer's limits in mind.
* Check that the chosen region offers Flex Consumption before the first deployment.
