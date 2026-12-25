# ADR 0023: Focus on access governance, with reporting first

**Status:** Accepted
**Date:** 2026-12-24

## In plain language

Lifecycle Hub began as an integration demo with a deadline. It is now a long-term project about access governance: who has access to what, should they still have it, and can we prove it? The next step is a Power BI report on the data the hub already records, followed by vendor file reconciliation and access reviews.

## Context

The date that shaped the original four phases no longer applies (ADR 0022). Phase 1 already works locally, including reconciliation and the audit query, but its results are only visible in an operator console made for people who know the system. The brief also ruled out describing the project as anything but integration, and had no access reviews.

## Options considered

1. **Finish the original phases:** resume Azure, then Microsoft Graph and dashboards. Shows cloud deployment, but costs money to run and adds little about governing access.
2. **Build access certification first:** goes straight to the central governance process, but it needs owners, managers and approved exceptions that don't exist yet, so it is a long time before there is anything to show.
3. **Reporting first, then vendor reconciliation, then certification:** starts from data that already exists, and each later release adds to the same report.

## Decision

Option 3. `docs/plans/roadmap.md` lists the releases and replaces the four phases. Access certification moves into scope. Azure and Entra ID move to "Later".

## Reasoning

<!-- Draft. Owner to revise in their own words. -->
The project should reflect processes, tools and outcomes that identity teams recognize, and be easy to explain to anyone. Reporting is where the owner has the least experience and wants the most practice, and it is what makes the results visible to people who will never open the code.

## Consequences

* The report needs simulated history, because a few days of local data show no trends. It must always be labeled as synthetic.
* Certification needs a wider access model first: owners, managers, approved exceptions, and revokes that reconciliation respects.
* The project may describe itself as access governance. It still makes no claim to enforce or certify regulatory compliance.
* Power BI Desktop runs only on Windows, so CI cannot open the report. The numbers are tested in SQL instead.
* Azure code stays dormant and will drift further from the running system.
