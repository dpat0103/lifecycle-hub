# ADR 0024: Replace the C# downstream app with Python

**Status:** Accepted
**Date:** 2026-12-24

## In plain language

The sample business application that the hub manages will be rewritten from C# to Python. The hub talks to it through a public standard, SCIM, so the change should not affect the hub's own logic. Until the new app is ready in `v0.3.0`, the C# app stays and keeps working.

## Context

ADR 0001 chose C# for the downstream app partly to gain .NET experience, which is no longer a priority. The app is about 2,500 lines with its tests, plus its own toolchain and CI job. `v0.3.0` needs the app to act as several applications, so it is about to change substantially either way.

## Options considered

1. **Keep the C# app and extend it:** no rewrite, but new work goes into a language the project no longer needs.
2. **Replace it with a Python app behind the same SCIM contract:** one language and one toolchain, at the cost of rebuilding something that works.
3. **Remove the app and use files only:** least code, but loses automatic provisioning, retries and drift repair, which are the strongest parts of the project.

## Decision

Option 2, during `v0.3.0`:

1. Write the SCIM, audit and development-only admin API tests in Python so they run over HTTP against either app, and pass them against the C# app.
2. Build the Python app, including the admin page, until it passes the same tests and demo scenarios 1 to 9.
3. Remove the C# app, its tests, the solution files and the .NET CI job.

The web framework is decision 21 in `AGENTS.md` Section 9, and how one app acts as several is decision 23.

## Reasoning

<!-- Draft. Owner to revise in their own words. -->
The C# was not helping the project itself. One language makes the whole system easier to maintain and to explain. Testing both apps against one contract makes the swap safe, and shows the value of a standard interface.

## Consequences

* When the C# app is removed, this supersedes the language choice in ADR 0001, and ADRs 0009 (EF Core), 0014 (App Service setup) and 0017 (JwtBearer) no longer apply as written. Their status is updated in that change.
* The SCIM contract and local development token (ADR 0011) stay. The `app` database stays unless decision 23 changes it.
* The dormant Bicep still describes a .NET app until Azure resumes.
* Until then, the C# app gets fixes only, no new features.
