# ADR 0013: Reconciliation policy per finding type

**Status:** Accepted
**Date:** 2026-12-09

## In plain language

The scheduled check fixes the safe, clear-cut problems on its own (someone with roles they should not have, or a former employee still active) and only reports the ones that need a person's judgement (accounts nobody in HR owns, or people missing an account).

## Context

AGENTS.md Section 9, decisions 1 (orphan accounts) and 4 (remediation mode per finding type).

## Options considered

1. **Report orphans and missing accounts; auto-remediate role drift and active leavers.**
2. **Report only:** reconciliation never changes anything.
3. **Fix everything and disable orphans.**

## Decision

Option 1.

| Finding | Action |
|---|---|
| `orphan_account` | report |
| `missing_account` | report (includes an employed worker whose account is inactive) |
| `directory_mismatch` | report (the directory is read-only, see AGENTS.md Section 9 item 8) |
| `role_drift` | auto-remediate through SCIM |
| `leaver_active` | auto-remediate through SCIM |

Each finding records its resolution: `open`, `auto_remediated`, `manually_resolved` (no longer seen on a later run) or `accepted` (a person accepted it and it is not reopened).

## Reasoning

<!-- Draft. Owner to revise in their own words. -->
Drift and active leavers have one correct answer that HR already states, so fixing them is safe. An orphan could be a service account or a contractor not in HR, and a missing account may be deliberate, so a person decides.

## Consequences

* Remediation goes through the same SCIM client as provisioning, so it is logged and audited the same way.
* App accounts are matched to workers by externalId, and by userName only when the account has no externalId, so remediation can never act on someone else's account.
* The policy lives in one table in `hub/core/reconciliation.py`, so changing it is a one-line change with a test.
