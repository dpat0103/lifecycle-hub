# ADR 0021: Upgrade to pay-as-you-go for App Service quota, keep B1

**Status:** Accepted
**Date:** 2026-12-14

## In plain language

The first deployment couldn't create the C# app's hosting plan, because the Azure free trial allows no App Service plans at all. The owner upgrades the subscription to pay-as-you-go and keeps the Basic (B1) plan, so the app never sleeps or hits a daily limit during dry runs and the demo. A free (F1) plan stays one setting away.

## Context

ADR 0014 chose a Linux App Service plan on the Basic tier with Always On. The owner's first deployment of T2, on 2026-12-14, failed with `SubscriptionIsOverQuotaForSku`: "Current Limit (B1 App Service instances): 0". A retry on F1 failed the same way. The subscription is a Free Trial (`quotaId` `FreeTrial_2014-09-01`), and its App Service quota is 0 for every size in every US region checked. Microsoft Learn's subscription limits page says free trial subscriptions "aren't eligible for limit or quota increases" and points to pay-as-you-go. Everything else in T2 deployed.

The trial has $200 of credit until about 2027-01-11, and the final demo is on 2027-01-06.

## Options considered

1. **Upgrade to pay-as-you-go, keep B1:** the credit and the 12-month free services carry over (Microsoft Learn, "Upgrade your Azure free account"). B1 costs $0.018 an hour in Central US (Azure retail prices, checked 2026-12-14), about $13 a month, paid from the credit until it ends. The spending limit is removed and can't be turned back on.
2. **Upgrade to pay-as-you-go, use F1:** free, but no Always On, so the app unloads after 20 idle minutes, and it answers HTTP 403 until midnight UTC after 60 CPU minutes in a day.
3. **Move the app to Container Apps (ADR 0014's alternative):** needs a Dockerfile, an image registry and a new deployment path, days of rework, and the trial may limit it too.

## Decision

Option 1. The owner upgrades the subscription to pay-as-you-go with the included Basic support plan, and dev keeps B1. The Bicep takes `appServiceSku` (`B1` or `F1`) so F1 remains a one-line fallback; Always On is set only on B1, because F1 rejects it.

## Reasoning

<!-- Draft. Owner to revise in their own words. -->
The credit covers B1 through the demo, and the demo shouldn't depend on an app that sleeps or shuts off for the rest of the day. Pay-as-you-go is the only documented route out of the trial's zero quota.

## Consequences

* The subscription has no spending limit. The $30 budget only sends alerts, so delete the resource group after the demo to bring the cost to zero.
* Upgrading makes the subscription eligible for quota but the docs don't say the quota changes by itself. If the App Service quota still reads 0 after the upgrade, request B1 = 1 for Central US on the portal's Quotas page.
* After the credit ends, B1 is the main recurring charge, about $13 a month while the plan exists. Service Bus Standard's base unit is in the 12-month free services (750 hours a month).
* ADR 0014 stands unchanged for dev. F1 is available through the parameter if cost ever matters more than cold starts.
