# ADR 0014: Azure App Service hosts the Downstream App

**Status:** Accepted
**Date:** 2026-12-12

## In plain language

In Azure, the C# business app runs on Azure App Service, Microsoft's managed web hosting. We upload the compiled app and Azure runs it. We don't build or store container images. The app stays running all the time, so the hub's calls never wait for it to wake up.

## Context

The Downstream App is a small ASP.NET Core app on .NET 10 with a SCIM endpoint and an audit API. Its admin page is served only in Development, so it won't be available in Azure. In Azure it needs a managed identity (to reach its database with no password), HTTPS, and Entra ID token validation (ADR 0005). Phase 2 has to have the joiner scenario working in Azure by Dec 20, and the owner wants the system complete quickly so the remaining time goes into review and understanding.

## Options considered

1. **App Service (Linux, Basic tier):** deploy the output of `dotnet publish` as a zip. Built-in managed identity and HTTPS. Deployment slots need the Standard tier or higher, so Basic doesn't have them. .NET 10 is a supported Linux runtime stack. With Always On set (it is off by default), the app keeps running, so there are no cold starts. Weakness: the plan has a fixed monthly cost even when idle.
2. **Container Apps (consumption):** runs a container image and scales to zero. The monthly free grant (180,000 vCPU-seconds, 2 million requests per subscription) probably covers a demo. Weaknesses: needs a Dockerfile and an image registry (Azure Container Registry is billed separately), adds a container build step to learn and maintain, and the first request after an idle period is slow.

## Decision

Option 1: a Linux App Service plan on the Basic tier, with one web app for the Downstream App, using a system-assigned managed identity.

## Reasoning

<!-- Draft. Owner to revise in their own words. -->
App Service is the shortest path to a working, secret-free deployment. No Dockerfile, no registry, and the deployment is the same `dotnet publish` output already built locally. The cost difference is small for a project of this size. Container Apps would add a whole new skill area (container images and registries) for no gain in what the project shows.

## Consequences

* Deployment is `dotnet publish` plus a zip deploy, run by the owner from a script, and later by GitHub Actions with OIDC (Phase 3).
* The Bicep must set `alwaysOn: true` on the web app.
* The App Service plan is a fixed monthly cost. Delete the resource group when it isn't needed, and rebuild it from Bicep (demo scenario 10).
* The app's Azure SQL connection uses its managed identity (`Authentication=Active Directory Managed Identity` in the connection string), so no SQL password exists.
* Azure chooses which .NET 10 patch version runs. If the app ever needs a specific patch, the fallback is a custom container on the same plan.
* The Basic plan could also host the Function App, which is the fallback if ADR 0015 has to be revisited.
* Update, 2026-12-14 (T2): the free trial allowed no App Service plans, so the subscription is upgraded to pay-as-you-go and dev keeps B1, in East US 2 because Central US still had no quota. The plan size is now a Bicep parameter, with F1 as a fallback (ADR 0021).
