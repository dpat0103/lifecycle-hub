"""Publishes lifecycle events to the Service Bus topic."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol

from azure.servicebus import ServiceBusClient, ServiceBusMessage

from lifecycle.events import LifecycleEventMessage


class EventPublisher(Protocol):
    """Anything that can put lifecycle events on the topic."""

    def publish(self, messages: Sequence[LifecycleEventMessage]) -> None:
        """Send the messages, or raise if Service Bus did not accept them."""


class ServiceBusEventPublisher:
    """Sends lifecycle events to a Service Bus topic."""

    def __init__(self, connection_string: str, topic: str) -> None:
        """Publish to ``topic`` in the namespace at ``connection_string``."""
        self._connection_string = connection_string
        self._topic = topic

    def publish(self, messages: Sequence[LifecycleEventMessage]) -> None:
        """Send the messages in one batch.

        The message ID is the idempotency key and the correlation ID travels in
        the broker's own field, so both are visible without parsing the body.
        """
        if not messages:
            return
        with (
            ServiceBusClient.from_connection_string(self._connection_string) as client,
            client.get_topic_sender(self._topic) as sender,
        ):
            sender.send_messages(
                [
                    ServiceBusMessage(
                        m.to_json(),
                        message_id=m.idempotency_key,
                        correlation_id=m.correlation_id,
                        subject=m.event_type,
                        content_type="application/json",
                        application_properties={
                            "event_type": m.event_type,
                            "hr_worker_id": str(m.person.get("hr_worker_id", "")),
                        },
                    )
                    for m in messages
                ]
            )
