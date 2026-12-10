# ADR 0012: Leaver and mover handling

**Status:** Accepted
**Date:** 2026-12-09

## In plain language

When someone leaves, their app account is switched off immediately but kept, with its roles, so the record of what they had stays intact. When someone changes department, they get their new roles first and lose the old ones straight after, in the same update.

## Context

AGENTS.md Section 9, decisions 2 and 3.

## Options considered

1. **Leaver: deactivate, keep account and roles. Mover: grant new, then revoke old, in one operation.**
2. **Leaver: deactivate and strip roles. Mover: revoke old, then grant new** (briefly fewer rights, never extra rights).
3. **Leaver as in 1, mover keeps old roles for a grace period** (needs a scheduled clean-up job).

## Decision

Option 1. A leaver becomes a SCIM `PATCH` setting `active` to `false`. A mover becomes one `PATCH` whose operations add the new roles before removing the old ones. Nothing is deleted. A rehire reactivates the account and sets its roles to the current mapping.

## Reasoning

<!-- Draft. Owner to revise in their own words. -->
Deactivation removes access at once while keeping the account and its roles as evidence. Granting before revoking means a mover is never left without the access their new job needs; because both happen in one request, the window with extra rights is a single request.

## Consequences

* A deactivated account still lists roles. Reports must show `active` next to roles so an inactive role holder is not mistaken for access.
* Deleting accounts after a retention period is out of scope and remains a possible later decision.
