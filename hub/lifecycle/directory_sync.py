"""Directory sync: links each person to their directory account.

The hub only reads the directory: whether it should also create or disable
directory accounts is AGENTS.md Section 9 item 8, still open. Until then this
consumer records the link (the directory object ID) so reconciliation and the
console can show it.
"""

from __future__ import annotations

import logging

from lifecycle import hub_store
from lifecycle.db import connect
from lifecycle.directory import Directory
from lifecycle.events import LifecycleEventMessage
from lifecycle.logs import correlated

COMPONENT = "directory-sync"
_LOGGER = logging.getLogger("lifecycle.directory_sync")


def link_person(
    hub_sql_connection: str, directory: Directory, message: LifecycleEventMessage
) -> str | None:
    """Record the directory object ID of the event's person. Returns the object ID found."""
    # TODO(owner): decide whether the hub manages directory accounts (Section 9 item 8).
    log = correlated(_LOGGER, message.correlation_id)
    upn = str(message.person.get("user_principal_name", ""))
    account = directory.find_by_upn(upn) if upn else None
    with connect(hub_sql_connection) as connection:
        event = hub_store.get_event(connection, message.event_id)
        if event is None:
            log.warning("event %s is not recorded; nothing to link", message.event_id)
            return None
        if account is None:
            log.info("no directory account for %s yet", upn)
            return None
        if hub_store.set_entra_object_id(connection, event.person_id, account.object_id):
            hub_store.add_audit(
                connection,
                component=COMPONENT,
                action="directory_linked",
                correlation_id=message.correlation_id,
                person_id=event.person_id,
                event_id=event.event_id,
                details={"object_id": account.object_id, "user_principal_name": upn},
            )
            log.info("linked %s to directory account %s", upn, account.object_id)
    return account.object_id
