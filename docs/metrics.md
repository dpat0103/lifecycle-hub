# Metric Definitions

What every number in the Power BI report means, how it is counted and what it leaves out. The report's measures are in `report/LifecycleHub.SemanticModel/definition/tables/Metrics.tmdl`, and the views behind them in `db/hub/V004__reporting_views.sql`.

## Terms used below

* **Finding:** one difference between what a system contains and what HR and the role rules say it should contain. A finding stays one finding for as long as runs keep seeing it.
* **As of:** the end of the last *successful* reconciliation run. Ages are measured to this moment, not to today, because the hub knows nothing newer. Every page shows it.
* **Finding status:**

| Status | Meaning | Value in the hub |
| --- | --- | --- |
| Open | Nobody has fixed or accepted it | `open` |
| Fixed automatically | The hub repaired it | `auto_remediated` |
| Closed later | An operator closed it, or a later run no longer saw it. This does not prove that a person fixed it | `manually_resolved` |
| Accepted | An operator decided to leave it as it is | `accepted` |

* **Finding type:** *leaver still active*, *orphan account* (no HR record), *role drift* (roles differ from the rules), *missing account* and *directory mismatch*.

## Findings

| Number | How it is counted | What to know |
| --- | --- | --- |
| **Findings** | All findings, by the date they were detected | Includes fixed and accepted ones |
| **Open findings** | Status is Open | Accepted findings are left out. They stay accepted even after the problem is gone, so counting them would give a number that never falls |
| **Open over 30 days** | Open, and more than 30 full days old at the as-of moment | |
| **Accepted findings** | Status is Accepted | Not on a page as its own card. Use the *Finding status* filter |
| **Open at month end** | Detected on or before the last day of the month, and not fixed, closed or accepted by then | For the current month, this is the position at the as-of moment. An accepted finding leaves the count on the day it was accepted |
| **Age** | 0 to 7, 8 to 30, or over 30 full days since detection | Open findings only |

## Time to resolve

Automatic fixes finish within minutes. Averaging them with the rest would hide slow manual work, so they are separate.

| Number | How it is counted | What to know |
| --- | --- | --- |
| **Average days to close** | Detected to closed, for findings that were *closed later* | Grouped by the month they closed. Open findings are left out, so a growing backlog does not show here. Read it next to *Open over 30 days* |
| **Hours to auto-fix** | Detected to fixed, for findings *fixed automatically* | Grouped by the month they were fixed. Most are fixed in the run that found them |

Accepted findings are in neither, although the hub records when they were accepted. Accepting is not resolving.

## Changes made by the hub

| Number | How it is counted | What to know |
| --- | --- | --- |
| **Failed operations** | Operations whose latest status is `failed` or `dead_lettered`, by the date they were created | See the two limits below |
| **Failure rate** | Failed operations divided by all operations | In the model, but not on a page |

1. Retrying an operation that came from an HR change overwrites its row. If the retry works, the earlier failure is no longer counted, and only `audit_entry` remembers it.
2. Every failed fix by reconciliation adds a new row. One lasting problem can count many times.

## Access today

| Number | How it is counted | What to know |
| --- | --- | --- |
| **Active accounts** | Accounts that reconciliation last saw as active in an app | Includes orphan accounts. The hub keeps the last state it saw, so an account deleted inside an app without being deactivated first still counts |
| **Roles held** | Each role on each active account | Someone with three roles counts three times |

These describe now and have no date, so the month filter does not change them. "Who held this role on a past date" is answered by the audit query in the operator console.

## Grouping

* **Department** is the person's current department, not the one they had when the finding was detected.
* **Unknown** is used where the hub has no matching person: orphan accounts, directory accounts with no HR record, and workers not read in yet.
* **Directory** is shown as the app for findings about the company directory.
* **Month** is when a finding was detected, an operation was created or an HR change was seen, unless the chart says otherwise.

## Audit detail

Right-click a column in *New findings* or *Failed operations*, or any bar on the Discrepancies page, to drill through to the evidence. The two line charts do not offer it, because they show a position or a closing month rather than when findings were detected. For findings that are still open, choose *Open* under *Finding status* on the Discrepancies page.

Drill through keeps the filters of the number you clicked. When they describe findings (type, status or age), the operations and HR changes are limited to the people in those findings. HR changes do not belong to an app, so an app filter does not narrow them. Match rows by **correlation ID** to follow one change through the hub.

## Checking the numbers

Run these against `hub_demo` with no filters on the page, and compare them with the cards:

```sql
SELECT COUNT(*) AS findings,
       SUM(IIF(finding_status = 'Open', 1, 0)) AS open_findings,
       SUM(IIF(finding_status = 'Open' AND age_days > 30, 1, 0)) AS open_over_30_days,
       AVG(IIF(finding_status = 'Closed later', days_to_resolve, NULL)) AS average_days_to_close,
       AVG(IIF(finding_status = 'Fixed automatically', days_to_resolve, NULL)) * 24 AS hours_to_auto_fix
FROM reporting.fact_finding;

SELECT SUM(is_failed) AS failed_operations FROM reporting.fact_provisioning_operation;

SELECT COUNT(DISTINCT account_key) AS active_accounts, COUNT(role_name) AS roles_held
FROM reporting.fact_account_role
WHERE account_status = 'Active';
```
