# ADR 0001: Python hub, C# downstream app, SCIM 2.0 between them

**Status:** Proposed (owner to review and accept)
**Date:** 2026-12-09

## In plain language

The part of the system that detects changes and coordinates everything is written in Python. The business application it keeps up to date is written in C#. They talk to each other only through SCIM, a public standard for managing user accounts, so either side could be replaced without changing the other.

## Context

The hub holds the most complex logic: change detection, idempotency, ordering, retries and reconciliation. The downstream app represents the kind of internal business application an enterprise runs, which is commonly built on .NET. The owner is strongest in Python and is learning C#.

## Options considered

1. **All Python:** fastest to build, but no .NET component, which is the most common stack for enterprise internal apps.
2. **All C#:** maximum .NET exposure, but the hardest logic would be written in the owner's least familiar language under a tight timeline.
3. **Python hub, C# app, standard contract between them:** each language used where it fits, joined by a real integration boundary.

## Decision

Option 3. The hub is Python. The downstream app is C# on ASP.NET Core. The only contract between them is SCIM 2.0 over HTTPS.

## Reasoning

<!-- Draft. Owner to revise in their own words. -->
The hardest logic should be written where the owner is strongest, so it can be made correct and well tested. A standard contract between the two sides is itself the point of an integration project: it shows how systems written by different teams in different languages stay in agreement.

## Consequences

* Two toolchains, two test suites and two build pipelines to maintain.
* The SCIM contract needs its own contract tests so the two sides cannot drift apart.
* Either side can be swapped, for example a second downstream app in another language.
