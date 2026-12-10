"""Audit writer: records every lifecycle event the topic delivers.

Its record is unique per event, so a redelivered or republished message is
written once. The audit trail is append-only: nothing in the hub updates or
deletes an entry.
"""

from __future__ import annotations

import logging

from lifecycle import hub_store
from lifecycle.db import connect
from lifecycle.events import LifecycleEventMessage
from lifecycle.logs import correlated

COMPONENT = "audit-writer"
_LOGGER = logging.getLogger("lifecycle.audit_writer")


def record_event(hub_sql_connection: str, message: LifecycleEventMessage) -> bool:
    """Write the audit entry for one delivered event. Returns False if it was already written."""
    with connect(hub_sql_connection) as connection:
        event = hub_store.get_event(connection, message.event_id)
        written = hub_store.add_audit(
            connection,
            component=COMPONENT,
            action="event_received",
            correlation_id=message.correlation_id,
            person_id=event.person_id if event else None,
            event_id=message.event_id,
            details={
                "event_type": message.event_type,
                "idempotency_key": message.idempotency_key,
                "hr_worker_id": message.person.get("hr_worker_id"),
                "hr_version": message.hr_version,
                "source": message.source,
            },
        )
    log = correlated(_LOGGER, message.correlation_id)
    if written:
        log.info("recorded %s event %s", message.event_type, message.idempotency_key)
    else:
        log.info("event %s was already recorded", message.idempotency_key)
    return written
