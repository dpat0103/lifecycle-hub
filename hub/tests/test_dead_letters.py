"""Resending a dead-lettered message: find it, republish, and only then remove it."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

import pytest

from lifecycle import dead_letters


@dataclass
class FakeMessage:
    message_id: str
    event_id: int | None = 1
    body: list[bytes] = field(init=False)
    enqueued_time_utc: None = None
    sequence_number: int = 0
    correlation_id: str | None = None
    delivery_count: int = 10
    dead_letter_reason: str | None = "MaxDeliveryCountExceeded"
    dead_letter_error_description: str | None = None

    def __post_init__(self) -> None:  # noqa: D105
        payload: dict[str, Any] = {"event_type": "leaver", "person": {"hr_worker_id": "W000001"}}
        if self.event_id is not None:
            payload["event_id"] = self.event_id
        self.body = [json.dumps(payload).encode()]


class FakeReceiver:
    """Hands out messages in small batches, as Service Bus often does."""

    def __init__(self, messages: list[FakeMessage], batch_size: int = 2) -> None:
        self._waiting = list(messages)
        self._batch_size = batch_size
        self.completed: list[str] = []
        self.abandoned: list[str] = []

    def receive_messages(self, max_message_count: int, max_wait_time: float) -> list[FakeMessage]:
        batch, self._waiting = self._waiting[: self._batch_size], self._waiting[self._batch_size :]
        return batch

    def complete_message(self, message: FakeMessage) -> None:
        self.completed.append(message.message_id)

    def abandon_message(self, message: FakeMessage) -> None:
        self.abandoned.append(message.message_id)


def _resend(
    receiver: FakeReceiver, message_id: str, republish: Any, subscription: str = "app-provisioner"
) -> bool:
    return dead_letters._resend_from(receiver, subscription, message_id, republish)  # type: ignore[arg-type]


def test_finds_a_message_beyond_the_first_batch() -> None:
    messages = [FakeMessage(f"m{i}", event_id=i) for i in range(5)]
    receiver = FakeReceiver(messages)
    calls: list[tuple[int, bool]] = []
    assert _resend(receiver, "m4", lambda event_id, retry: calls.append((event_id, retry)))
    assert calls == [(4, True)]
    assert receiver.completed == ["m4"]
    assert sorted(receiver.abandoned) == ["m0", "m1", "m2", "m3"]


def test_only_the_provisioner_retries_failed_operations() -> None:
    receiver = FakeReceiver([FakeMessage("m1", event_id=7)])
    calls: list[tuple[int, bool]] = []
    assert _resend(receiver, "m1", lambda e, r: calls.append((e, r)), subscription="audit-writer")
    assert calls == [(7, False)]


def test_a_failed_republish_leaves_the_message_dead_lettered() -> None:
    receiver = FakeReceiver([FakeMessage("m1")])

    def fail(event_id: int, retry: bool) -> None:
        raise RuntimeError("Service Bus is down")

    with pytest.raises(RuntimeError):
        _resend(receiver, "m1", fail)
    assert receiver.completed == []
    assert receiver.abandoned == ["m1"]


def test_unknown_message_and_message_without_event() -> None:
    receiver = FakeReceiver([FakeMessage("m1")])
    assert not _resend(receiver, "missing", lambda e, r: None)
    assert receiver.abandoned == ["m1"]

    receiver = FakeReceiver([FakeMessage("junk", event_id=None)])
    with pytest.raises(ValueError, match="no event ID"):
        _resend(receiver, "junk", lambda e, r: None)
    assert receiver.completed == []


def test_unknown_subscription_is_refused() -> None:
    with pytest.raises(ValueError, match="unknown subscription"):
        dead_letters.resend("Endpoint=sb://x/", "topic", "nope", "m1", lambda e, r: None)
