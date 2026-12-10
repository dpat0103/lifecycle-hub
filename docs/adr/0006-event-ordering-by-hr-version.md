# ADR 0006: Per-person ordering by HR version numbers

**Status:** Accepted
**Date:** 2026-12-09

## In plain language

Every change to a worker in HR gets a higher version number. Each event carries that number, and the hub never applies an event that is older than the last one it applied for the same person. A late "joiner" can therefore never undo a "leaver".

## Context

Service Bus delivers at least once and, without sessions, in no guaranteed order. Two events for the same person (for example a transfer followed by a termination) can arrive out of order or be processed in parallel. AGENTS.md Section 8 requires that a leaver is never undone by a late joiner.

## Options considered

1. **Service Bus sessions keyed by person:** the broker delivers one person's events in order to one consumer at a time. Ordering depends on the broker and on the emulator's session support, and a redelivered old message can still arrive after a newer one was completed.
2. **Version numbers checked in the database:** each HR change increments `hr.worker.version`. The provisioner records the version it applied per person and app, and skips anything older. Works the same with any transport.
3. **Both:** sessions for delivery order plus the version check as a guard. Most robust, most moving parts.

## Decision

Option 2. The provisioner takes a per-person lock (`sp_getapplock`) while it checks the last applied version and applies the change, so two instances cannot race on the same person. Events older than the last applied version are recorded as `skipped`.

## Reasoning

<!-- Draft. Owner to revise in their own words. -->
The check is plain logic that can be unit tested, behaves identically in the emulator and in Azure, and does not tie correctness to a broker feature.

## Consequences

* HR must increment the worker version on every change. The simulated HR system does this; a real feed would need an equivalent (for example a last-modified timestamp).
* Skipped events are visible as `skipped` provisioning operations, so nothing is dropped silently.
* The per-person lock serializes work for one person only; different people still run in parallel.
