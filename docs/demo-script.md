# Demo script

The acceptance scenarios from AGENTS.md Section 12, step by step in the three local web pages. Each one is also automated: `pwsh scripts/run-scenarios.ps1 -Scenario <name>` runs it and checks the outcome.

## Before the demo

```powershell
pwsh scripts/dev-reset.ps1 -Seed 40
pwsh scripts/start-all.ps1
```

Open three browser tabs:

* **HR**: <http://localhost:7080/>
* **Console**: <http://localhost:7071/console/>
* **App admin**: <http://localhost:5281/admin>

Every person, name and email is synthetic. Wait for the console's overview to show the seeded people (most active, a few terminated) and 0 operations pending, about a minute after the start.

The hub reads HR every 30 seconds. To skip the wait, press **Run ingest now** on the console's overview.

## 1. Joiner (`joiner`)

1. **HR**: under *Hire someone*, pick a department and job, then press **Hire**. Note the new worker ID.
2. **Console**: open *People*, search for the worker ID and open them. Within seconds the joiner event shows *succeeded*, and the account has the roles the rules in *Rules* map to that department and job.
3. **App admin**: the account is there, with `externalId` set to the worker ID.

## 2. Mover (`mover`)

1. **HR**: in the *Workers* table, pick a new department and job for an active worker and press **Transfer**.
2. **Console**: on the person's page, the mover event succeeds. The account's roles change to the new mapping. New roles are granted before old ones are removed, in one SCIM request (ADR 0012).
3. Press **History** for the account on the **App admin** page to see when each role started and ended.

## 3. Leaver (`leaver`)

1. **HR**: press **Terminate** for an active worker.
2. **Console**: the leaver event succeeds and the account becomes *inactive*. It keeps its roles, as ADR 0012 decided. The audit trail shows when the event was detected and when the app was updated.

## 4. App down (`app-down`)

1. Stop the app: `pwsh scripts/stop-app.ps1`.
2. **HR**: terminate another active worker.
3. **Console**: the leaver event's operation stays *pending*, and its attempt count and error grow. The overview shows the app as down.
4. Start the app within about two minutes: `pwsh scripts/start-app.ps1 -Background`.
5. **Console**: the operation succeeds on the next attempt. There is one operation for the event, never a duplicate.

If you wait longer, the message is dead-lettered. It appears on the console's *Dead letters* page. Press **Resend** once the app is back.

## 5. Duplicate delivery (`duplicate`)

1. **Console**: on *Events*, press **Send again** on any succeeded event.
2. The person's audit trail shows `duplicate_skipped`. The operation count does not change, and the app account's *Updated* time on the **App admin** page stays the same.

## 6. Bad HR row (`bad-row`)

1. **HR**: under *Drop a nightly file*, tick every bad row kind and press **Drop file**.
2. **Console**: within about a minute, *Ingest* shows a new `hr_file` batch that *succeeded*. Each bad row is under *Quarantined rows* with its reason, and the rest of the file was processed.

## 7. Drift (`drift`)

1. **App admin**: grant `tickets.admin` to an active user, outside the hub.
2. **Console**: on *Reconciliation*, press **Run reconciliation now**.
3. A `role drift` finding appears for that person as *auto_remediated*, and the role is gone from the **App admin** page (ADR 0013).

## 8. Orphan (`orphan`)

1. **App admin**: create a local account such as `contractor@example.test`.
2. **Console**: run reconciliation. An `orphan account` finding stays *open*. Orphans are reported, never changed automatically (ADR 0013).
3. Press **Accept** with a note such as "approved contractor". Later runs keep it accepted.

## 9. Audit query (`audit`)

1. Note the time, then transfer a worker so they lose a role (for example from `SAL` to `ENG`).
2. **Console**: open *Reports*, choose the role, and show its holders *as of* the time you noted: the worker is listed. Clear the time to see who holds it now: the worker is gone.

The answer comes from the app's own temporal tables, so it also covers changes made outside the hub.

## 10. Rebuild

Deploying everything from Bicep is paused with Azure (ADR 0022).

## 11. Report

Not part of `run-scenarios.ps1`: it is done by hand in Power BI Desktop. Set it up first (`docs/runbook.md`, Report).

1. **Overview**: failed operations jump in one month. Average days to close falls over the year, while a few findings have been open for more than 30 days.
2. Right-click the tallest *Failed operations* column and choose **Drill through > Audit detail**. *What the hub did* lists the failures first, with the error, the time and the correlation ID.
3. **Discrepancies**: one department has far more findings than the rest. Right-click its bar and drill through to see who they are.

## Following one change end to end

Every event has a correlation ID. Click it in the console (the *Trace* column) to see each step recorded under it. Search `.local/hub.log` and `.local/app.log` for the same ID to see the log lines from both sides.
