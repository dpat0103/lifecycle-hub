# ADR 0007: Idempotency key is worker ID, event type and HR version

**Status:** Accepted
**Date:** 2026-12-09

## In plain language

Two events are "the same event" when they are about the same worker, are the same kind of change and come from the same HR version. The database refuses to store the same event twice, and each app is changed at most once per event.

## Context

Ingest can run more than once over the same HR data (the timer and the nightly file can both see a change), and Service Bus can deliver a message more than once. Both must have the same effect as doing it once.

## Options considered

1. **HR worker ID + event type + HR version:** short, readable and stable across sources. Relies on HR versions (ADR 0006).
2. **Hash of worker ID, event type and the changed values:** no version needed, but two genuinely separate changes that happen to produce the same values (transfer away and back) would collide.
3. **Source + batch ID + row number:** unique per delivery, so it cannot recognise the same change seen through the database and through the file.

## Decision

Option 1, formatted as `<hr_worker_id>:<event_type>:v<hr_version>`. `lifecycle_event.idempotency_key` is unique, and `provisioning_operation` is unique on `(event_id, app_id)`.

## Reasoning

<!-- Draft. Owner to revise in their own words. -->
The key is meaningful to a person reading the audit trail, and it falls out of the ordering decision rather than adding a second mechanism.

## Consequences

* A duplicate event at ingest is rejected by the unique constraint and is not published twice.
* A duplicate delivery to the provisioner finds a succeeded operation for the same event and app and does nothing, recording that it ignored a duplicate.
