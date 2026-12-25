# ADR 0026: Store the Power BI report as a text project

**Status:** Accepted
**Date:** 2026-12-24

## In plain language

Power BI can save a report as one binary file or as a folder of text files. The project uses the folder, so every change to the report can be read and reviewed like any other code, and no data is stored in the repository.

## Context

Pull requests are how changes to this project are reviewed, and the report's formulas and pages will change in every later release.

## Options considered

1. **A single `.pbix` file:** opens with a double click everywhere, but Git cannot show what changed, and the file contains a copy of the imported data.
2. **A Power BI project (`.pbip`):** text files for the data model (TMDL) and the pages (PBIR). Changes show up in a pull request. Newer than `.pbix`, and it needs Power BI Desktop on Windows to open.

## Decision

Option 2, in `report/`. The model imports the `reporting` views, so all reshaping stays in SQL and every total is a measure. Git ignores the local data cache and personal settings.

## Reasoning

A report whose formulas cannot be reviewed is hard to trust. Text files let a reader check a measure against `docs/metrics.md` without opening Power BI.

## Consequences

* A new copy of the repository opens with empty charts until someone refreshes it against a local database.
* Power BI Desktop may rewrite files in its own layout when it saves. Review the diff and commit only intended changes.
* CI cannot open the report. The views are tested on SQL Server, and the measures are compared with SQL by hand when they change.
