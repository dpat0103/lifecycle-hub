# ADR 0027: Give the report its own read-only login

**Status:** Accepted
**Date:** 2026-12-24

## In plain language

Power BI signs in to the database as `lifecyclehub_report`, a login that can read the reporting views and nothing else. If its password leaked, nobody could use it to change data or read the hub's own tables.

## Context

Locally, every component signs in as the SQL Server administrator. The report only ever needs to read a few views.

## Options considered

1. **The local administrator login (`sa`):** already exists, but gives a reporting tool full control of every database, which breaks the least privilege rule in `AGENTS.md` Section 3.
2. **A read-only login for the `reporting` schema:** a little setup, and it shows the pattern a real environment would use.

## Decision

Option 2. The migration creates the role `reporting_reader`, with `SELECT` on the `reporting` schema only. `scripts/db-migrate.ps1` creates the login and adds it to the role in each hub database. The password comes from `REPORTING_SQL_PASSWORD` in `.env`, and is a local-only value.

## Reasoning

A project about access governance should apply least privilege to itself. The views and the hub's tables have the same owner, so SQL Server lets the login read a view without any permission on the tables behind it.

## Consequences

* Integration tests check that the login can read every view, and cannot read a table or delete a row.
* Power BI asks for the login once on each computer and stores it outside the repository.
* The views include names and correlation IDs, because audit detail needs them. Real personal data would need a decision about who may see it.
* An Azure deployment would use an Entra identity in the same role instead of a password.
