# ADR 0010: Plain versioned SQL scripts for database migrations

**Status:** Accepted
**Date:** 2026-12-09

## In plain language

Each database change is a numbered SQL file in `/db`. A small PowerShell script applies, in order, the files a database has not seen yet, and records which ones it applied.

## Context

There are three databases (`hr`, `hub`, `app`) owned by a Python system, a simulated HR system and a C# app. Temporal tables need exact DDL.

## Options considered

1. **Plain versioned SQL scripts with a small runner:** one approach for all three databases, readable DDL, no new dependency.
2. **DbUp:** a mature runner, but adds a .NET dependency to apply Python-owned schemas.
3. **EF Core migrations for the app database, SQL scripts for the others:** two mechanisms, and generated DDL for temporal tables is harder to review.

## Decision

Option 1. Files are named `V<NNN>__<description>.sql` under `db/<database>/`. `scripts/db-migrate.ps1` applies them through `sqlcmd` inside the SQL Server container and records each in a `schema_version` table. Scripts are never edited after they are applied; a change is a new script.

## Reasoning

<!-- Draft. Owner to revise in their own words. -->
SQL is the common language of all three systems, and reviewing DDL directly is the clearest way to see constraints and temporal settings.

## Consequences

* No automatic down-migrations. Local resets rebuild from scratch.
* Phase 2 needs a way to run the same scripts against Azure SQL (for example `sqlcmd` in the deployment pipeline).
