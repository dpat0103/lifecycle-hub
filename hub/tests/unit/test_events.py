"""The lifecycle event message format and error classification."""

from __future__ import annotations

import pyodbc
import pytest

from lifecycle.events import InvalidMessageError, LifecycleEventMessage, is_smoke_message
from lifecycle.hub_store import EventRow


def _event() -> EventRow:
    return EventRow(
        event_id=7,
        person_id=3,
        event_type="joiner",
        source="hr_database",
        hr_version=1,
        detected_at="2026-12-01T10:00:00.000Z",
        payload={"person": {"hr_worker_id": "W000003"}, "previous": None},
        idempotency_key="W000003:joiner:v1",
        correlation_id="5b0c6c1e-8a8e-4c7b-9a51-1f0e2b7d9c11",
    )


def test_round_trip() -> None:
    message = LifecycleEventMessage.from_event(_event())
    assert LifecycleEventMessage.from_json(message.to_json()) == message


@pytest.mark.parametrize("body", ["", "not json", "[]", '{"event_id": 1}', '{"event_id": "x"}'])
def test_malformed_bodies_are_rejected(body: str) -> None:
    with pytest.raises(InvalidMessageError):
        LifecycleEventMessage.from_json(body)


def test_smoke_messages_are_recognized() -> None:
    assert is_smoke_message({"smoke": "true"})
    assert is_smoke_message({"smoke": "True"})
    assert not is_smoke_message({"smoke": "false"})
    assert not is_smoke_message(None)
    assert not is_smoke_message({})


def test_deadlock_victims_are_recognized() -> None:
    from lifecycle.db import is_deadlock

    assert is_deadlock(pyodbc.Error("40001", "[40001] Transaction was deadlocked (1205)"))
    assert not is_deadlock(pyodbc.Error("23000", "duplicate key"))
    assert not is_deadlock(ValueError("40001"))
