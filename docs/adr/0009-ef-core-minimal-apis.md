# ADR 0009: EF Core with minimal APIs for the Downstream App

**Status:** Accepted
**Date:** 2026-12-09

## In plain language

The C# app uses Entity Framework Core to read and write its database, and declares its web endpoints as small functions rather than controller classes.

## Context

The Downstream App has a handful of SCIM endpoints over two tables, both system-versioned temporal tables. The owner is learning C#, so conventional, well-documented choices matter.

## Options considered

1. **EF Core + minimal APIs:** EF Core maps temporal tables natively (`IsTemporal`, `TemporalAsOf`). Minimal APIs keep each endpoint close to its logic, similar in feel to FastAPI.
2. **EF Core + controllers:** more structure and ceremony than a few endpoints need.
3. **Dapper + minimal APIs:** full control over SQL, but more hand-written mapping and no built-in temporal query support.

## Decision

Option 1.

## Reasoning

<!-- Draft. Owner to revise in their own words. -->
EF Core removes mapping code and has first-class temporal support, which the audit query needs. Minimal APIs are the current default for small ASP.NET Core services.

## Consequences

* The schema is owned by SQL scripts (ADR 0010), so EF Core maps existing tables and does not create or migrate them.
* SCIM contract tests can swap SQL Server for EF Core's in-memory provider; anything temporal is covered by tests against SQL Server.
