# ADR 0021: Pay-as-you-go and West US 2 for the Downstream App's B1 plan

**Status:** Accepted
**Date:** 2026-12-14

## In plain language

The first deployment couldn't create the C# app's hosting plan, because the Azure free trial allows no App Service plans at all. The owner upgraded the subscription to pay-as-you-go and kept the Basic (B1) plan, so the app never sleeps or hits a daily limit during dry runs and the demo. Even then, Central US had no App Service quota and a request for it was declined, so only the C# app runs in West US 2. Everything else stays in Central US. A free (F1) plan stays one setting away.

## Context

ADR 0014 chose a Linux App Service plan on the Basic tier with Always On. The owner's first deployment of T2, on 2026-12-14, failed with `SubscriptionIsOverQuotaForSku`: "Current Limit (B1 App Service instances): 0". A retry on F1 failed the same way. The subscription is a Free Trial (`quotaId` `FreeTrial_2014-09-01`), and its App Service quota is 0 for every size in every US region checked. Microsoft Learn's subscription limits page says free trial subscriptions "aren't eligible for limit or quota increases" and points to pay-as-you-go. Everything else in T2 deployed.

The trial has $200 of credit until about 2027-01-11, and the final demo is on 2027-01-06.

## Options considered

1. **Upgrade to pay-as-you-go, keep B1:** the credit and the 12-month free services carry over (Microsoft Learn, "Upgrade your Azure free account"). B1 costs $0.018 an hour in Central US (Azure retail prices, checked 2026-12-14), about $13 a month, paid from the credit until it ends. The spending limit is removed and can't be turned back on.
2. **Upgrade to pay-as-you-go, use F1:** free, but no Always On, so the app unloads after 20 idle minutes, and it answers HTTP 403 until midnight UTC after 60 CPU minutes in a day.
3. **Move the app to Container Apps (ADR 0014's alternative):** needs a Dockerfile, an image registry and a new deployment path, days of rework, and the trial may limit it too.

After the upgrade, the portal's quota page showed B1 at 30 in East US, East US 2, West Central US and the West US regions, but still 0 in Central US, North Central US and South Central US. A request for 1 B1 instance in Central US was declined. The quota page turned out to be unreliable: a deployment to East US 2 failed with a B1 limit of 0 even though the page showed 30. A validation-only deployment of a test plan (which creates nothing) passed for B1 in West US 2 and West Central US and failed in East US and East US 2. So the region was a second choice:

* **Ask again through a support ticket:** keeps one region, but an unknown wait during a phase due on Dec 20.
* **Run only the App Service in West US 2:** passes validation today, and it's a major region, so less likely to run short of capacity than West Central US. The app reaches its database in Central US across regions.

## Decision

Option 1. The owner upgraded the subscription to pay-as-you-go with the included Basic support plan, and dev keeps B1. The App Service plan and site run in West US 2; every other resource stays in Central US. The Bicep takes `appServiceSku` (`B1` or `F1`) and `appServiceLocation` (defaults to the main region), so both are one-line changes. Always On is set only on B1, because F1 rejects it.

## Reasoning

<!-- Draft. Owner to revise in their own words. -->
The credit covers B1 through the demo, and the demo shouldn't depend on an app that sleeps or shuts off for the rest of the day. Pay-as-you-go is the only documented route out of the trial's zero quota. West US 2 had quota the day it was needed, and a few milliseconds between regions cost nothing at demo volumes.

## Consequences

* The subscription has no spending limit. The $30 budget only sends alerts, so delete the resource group after the demo to bring the cost to zero.
* Every SCIM and audit call from the hub, and every query from the app to its database, crosses from one region to the other. That adds some milliseconds per call, which doesn't matter at demo volumes. Data transfer between US regions is billed per GB, far below any noticeable cost here.
* The SQL firewall rule "allow Azure services" admits Azure addresses from every region, so the app needs no new rule; Entra authentication remains the gate (ADR 0018).
* If Central US quota appears later, removing the `appServiceLocation` line moves the app back. A move recreates the plan and site, so the app's identity changes and its database user must be created again (T4).
* After the credit ends, B1 is the main recurring charge, about $12 a month in West US 2 ($0.017 an hour) while the plan exists. Service Bus Standard's base unit is in the 12-month free services (750 hours a month).
* ADR 0014 stands unchanged for dev. F1 is available through the parameter if cost ever matters more than cold starts.
