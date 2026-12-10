"""The dead-letter queues of the hub's subscriptions, for the operator console.

A message lands in a dead-letter queue when every delivery failed (an app was
down for too long) or it was not a lifecycle event at all. The console lists
them and can resend one. Resending publishes the recorded event again, which
is safe because consumers are idempotent, and only then removes the message
from the dead-letter queue, so a failure in between never loses it.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

from azure.servicebus import (
    ServiceBusClient,
    ServiceBusReceivedMessage,
    ServiceBusReceiver,
    ServiceBusSubQueue,
)

SUBSCRIPTIONS = ("app-provisioner", "audit-writer", "directory-sync")
_PEEK_LIMIT = 100
# The most dead-lettered messages one resend looks through.
_SEARCH_LIMIT = 2000


def _summary(subscription: str, message: ServiceBusReceivedMessage) -> dict[str, Any]:
    body: dict[str, Any] = {}
    try:
        parsed = json.loads(b"".join(message.body).decode("utf-8"))
        if isinstance(parsed, dict):
            body = parsed
    except (ValueError, TypeError):
        pass
    person = body.get("person") if isinstance(body.get("person"), dict) else {}
    return {
        "subscription": subscription,
        "message_id": message.message_id,
        "sequence_number": message.sequence_number,
        "correlation_id": message.correlation_id,
        "enqueued_at": message.enqueued_time_utc.isoformat() if message.enqueued_time_utc else None,
        "delivery_count": message.delivery_count,
        "reason": message.dead_letter_reason,
        "description": message.dead_letter_error_description,
        "event_id": body.get("event_id"),
        "event_type": body.get("event_type"),
        "hr_worker_id": person.get("hr_worker_id") if person else None,
    }


def peek(connection_string: str, topic: str) -> list[dict[str, Any]]:
    """Up to 100 dead-lettered messages per subscription, without removing them."""
    found: list[dict[str, Any]] = []
    with ServiceBusClient.from_connection_string(connection_string) as client:
        for subscription in SUBSCRIPTIONS:
            with client.get_subscription_receiver(
                topic, subscription, sub_queue=ServiceBusSubQueue.DEAD_LETTER
            ) as receiver:
                for message in receiver.peek_messages(max_message_count=_PEEK_LIMIT):
                    found.append(_summary(subscription, message))
    return found


def resend(
    connection_string: str,
    topic: str,
    subscription: str,
    message_id: str,
    republish: Callable[[int, bool], None],
) -> bool:
    """Republish a dead-lettered event and remove it from the dead-letter queue.

    Args:
        connection_string: Service Bus connection string.
        topic: The lifecycle topic.
        subscription: The subscription whose dead-letter queue holds the message.
        message_id: The message to resend.
        republish: Publishes the recorded event with this ID again. The flag says
            whether failed provisioning operations should be retried, which is
            only the case for the provisioner's own dead letters.

    Returns:
        False if no such message was found.

    Raises:
        ValueError: If the subscription is unknown or the message carries no event ID.
    """
    if subscription not in SUBSCRIPTIONS:
        raise ValueError(f"unknown subscription {subscription}")
    with (
        ServiceBusClient.from_connection_string(connection_string) as client,
        client.get_subscription_receiver(
            topic, subscription, sub_queue=ServiceBusSubQueue.DEAD_LETTER, max_wait_time=5
        ) as receiver,
    ):
        return _resend_from(receiver, subscription, message_id, republish)


def _resend_from(
    receiver: ServiceBusReceiver,
    subscription: str,
    message_id: str,
    republish: Callable[[int, bool], None],
) -> bool:
    held: list[ServiceBusReceivedMessage] = []
    target: ServiceBusReceivedMessage | None = None
    try:
        # A receive returns whatever is ready, often fewer than asked for, so keep
        # receiving until the message turns up or the queue has nothing more.
        while target is None and len(held) < _SEARCH_LIMIT:
            batch = receiver.receive_messages(max_message_count=_PEEK_LIMIT, max_wait_time=2)
            if not batch:
                break
            for message in batch:
                if target is None and message.message_id == message_id:
                    target = message
                else:
                    held.append(message)
    finally:
        # Give every other message back straight away instead of holding its lock.
        for message in held:
            receiver.abandon_message(message)
    if target is None:
        return False
    event_id = _summary(subscription, target)["event_id"]
    if not isinstance(event_id, int):
        receiver.abandon_message(target)
        raise ValueError(f"message {message_id} carries no event ID; it cannot be resent")
    try:
        republish(event_id, subscription == "app-provisioner")
    except BaseException:
        receiver.abandon_message(target)
        raise
    # Only now is the message removed: a failure above leaves it dead-lettered.
    receiver.complete_message(target)
    return True
