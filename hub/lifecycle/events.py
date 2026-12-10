"""The lifecycle event message published to the ``lifecycle-events`` topic.

The message is self-contained: it carries the person's HR state at the event's
version, so consumers never have to read HR. The provisioner still loads the
event row by ID, because the hub database is the record of truth for what was
detected.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from lifecycle.hub_store import EventRow

SMOKE_PROPERTY = "smoke"


class InvalidMessageError(ValueError):
    """A message on the topic that is not a lifecycle event this hub understands."""


@dataclass(frozen=True)
class LifecycleEventMessage:
    """The body of one lifecycle event message."""

    event_id: int
    idempotency_key: str
    event_type: str
    correlation_id: str
    hr_version: int
    source: str
    detected_at: str
    person: dict[str, Any]
    previous: dict[str, Any] | None

    @classmethod
    def from_event(cls, event: EventRow) -> LifecycleEventMessage:
        """Build the message for a recorded event."""
        return cls(
            event_id=event.event_id,
            idempotency_key=event.idempotency_key,
            event_type=event.event_type,
            correlation_id=event.correlation_id,
            hr_version=event.hr_version,
            source=event.source,
            detected_at=event.detected_at,
            person=dict(event.payload["person"]),
            previous=event.payload.get("previous"),
        )

    def to_json(self) -> str:
        """The message body."""
        return json.dumps(self.__dict__, sort_keys=True)

    @classmethod
    def from_json(cls, body: str) -> LifecycleEventMessage:
        """Parse a message body.

        Raises:
            InvalidMessageError: If the body is not a well-formed lifecycle event.
        """
        try:
            data = json.loads(body)
            return cls(
                event_id=int(data["event_id"]),
                idempotency_key=str(data["idempotency_key"]),
                event_type=str(data["event_type"]),
                correlation_id=str(data["correlation_id"]),
                hr_version=int(data["hr_version"]),
                source=str(data["source"]),
                detected_at=str(data["detected_at"]),
                person=dict(data["person"]),
                previous=data.get("previous"),
            )
        except (ValueError, KeyError, TypeError) as error:
            raise InvalidMessageError(f"not a lifecycle event message: {error}") from error


def is_smoke_message(properties: dict[str, Any] | None) -> bool:
    """Whether a message is the local stack smoke check's, which consumers ignore."""
    return bool(properties) and str((properties or {}).get(SMOKE_PROPERTY, "")).lower() == "true"
