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

The goal is a well-rounded identity and access management project that shows processes, tools and outcomes the industry recognizes, and that can be explained to anyone. It should keep growing over time as a way to sharpen those skills, rather than being built for one occasion.

Reporting comes first because Power BI is where the owner has the least experience, and because showing outcomes clearly matters as much as producing them. Vendor reconciliation comes next because comparing user and role data from different sources, and flagging what does not match, is familiar and practical work. Certification follows because it needs the owners and managers that release adds.

## Consequences

* The report needs simulated history, because a few days of local data show no trends. It must always be labeled as synthetic.
* Certification needs a wider access model first: owners, managers, approved exceptions, and revokes that reconciliation respects.
* The project may describe itself as access governance. It still makes no claim to enforce or certify regulatory compliance.
* Power BI Desktop runs only on Windows, so CI cannot open the report. The numbers are tested in SQL instead.
* Azure code stays dormant and will drift further from the running system.
