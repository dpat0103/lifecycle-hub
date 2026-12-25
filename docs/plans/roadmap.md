# Roadmap

Lifecycle Hub answers three questions: who has access to what, should they still have it, and can we prove it? This page lists the releases that get there. It replaces the original four phases (ADR 0023). There are no fixed dates: a release ships when its "done when" list is true.

| Release | Theme | State |
| --- | --- | --- |
| `v0.1.0` | Local version: joiners, movers, leavers, reconciliation, audit query, web pages | Released |
| `v0.2.0` | Reporting: SQL reporting views, simulated history, first Power BI report | Released, see `v0.2-reporting.md` |
| `v0.3.0` | Vendor reconciliation: Python replaces the C# app, vendor file source, owners and managers | **Next**, not planned in detail yet |
| `v0.4.0` | Access certification: review campaigns, decisions, verified removal, evidence | Planned |
| `v1.0.0` | Showcase: polished report, recorded demo, case study | Planned |
| Later | Entra ID, reminder automation, assisted review, Azure | Not scheduled |

Only the active release has a detailed plan. The others are planned in detail when they start.

## v0.2.0 Reporting

The hub already records findings, runs, events and failures. This release makes them readable by someone who does not know the system.

**Done when:** a three-page Power BI report, built on tested SQL views, shows whether access is in good shape, what is wrong and where, and the evidence behind any number.

## v0.3.0 Vendor reconciliation

Many real applications have no provisioning API. Someone exports a file of users and roles, compares it with what should be true, and chases the differences. This release adds that case.

* A Python Downstream App replaces the C# one and can act as more than one connected app (ADR 0024)
* A disconnected vendor app that is known only through a file export, with realistic problems: mismatched IDs, renamed roles, duplicate rows, and accounts nobody owns
* Each app and role has an owner, and each person's manager is kept in the hub
* New finding types for vendor data and for missing or invalid owners
* The report gains views by vendor, discrepancy type and age

**Done when:** a vendor file is ingested, its bad rows are quarantined, its discrepancies appear as findings with an owner, and a fix made by hand is confirmed by the next file.

## v0.4.0 Access certification

Reconciliation checks access against rules. Certification asks a person whether the access is still right.

* Approved exceptions: access outside the role mapping rules, with an owner, a reason and an expiry date. Without these, reviewers would see only access the rules already grant, plus orphan accounts, because reconciliation removes every extra role
* Campaigns that take a snapshot of access and assign each item to a reviewer
* Approve, revoke and reassign, with reminders and escalation for overdue items. Nobody reviews their own access
* A revoke that lasts: today reconciliation would restore any role that a rule grants (AGENTS.md Section 9, decision 20)
* Removal is confirmed by reading the app again, not assumed
* Evidence for each item: what was reviewed, who decided, when, and when removal was confirmed
* The report gains completion rate, overdue reviews, revoke rate and time to remove access

**Done when:** a campaign runs from launch to closure on connected and disconnected apps, and the evidence for any item can be exported.

## v1.0.0 Showcase

* README, architecture diagram and glossary describe the finished system
* The Power BI report is polished and has screenshots in `docs/images/`
* A recorded demo of about five minutes, using synthetic data
* A short case study in plain language: the problem, the approach, the results and what was learned
* Every ADR is accepted, with its reasoning in the owner's own words

**Done when:** someone outside IT can watch the demo and say what problem it solves.

## Later

Candidates, in no fixed order. None blocks `v1.0.0`.

* **Entra ID:** read a real test tenant through Microsoft Graph in place of the fake directory, read only
* **Reminder automation:** notify reviewers and escalate, for example with Power Automate
* **Assisted review:** summarize the context for a reviewer. A person always decides
* **Azure:** the paused deployment (ADR 0022, `phase-2-azure.md`). It needs updating after the C# app is replaced
