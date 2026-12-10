"""Smoke check for the local stack.

Connects to SQL Server, writes and reads a blob in Azurite, and sends and
receives a message through the Service Bus emulator. Run it through
``pwsh scripts/smoke.ps1``, which sets the connection settings.
"""

from __future__ import annotations

import os
import sys
import uuid

import pyodbc
from azure.servicebus import ServiceBusClient, ServiceBusMessage
from azure.storage.blob import BlobServiceClient

SMOKE_CONTAINER = "smoke"
SMOKE_SUBSCRIPTION = "smoke"


def check_sql() -> str:
    """Return the SQL Server version string, proving the connection works."""
    with pyodbc.connect(os.environ["HUB_SQL_CONNECTION"], timeout=10) as connection:
        query = "SELECT CAST(SERVERPROPERTY('ProductVersion') AS NVARCHAR(50))"
        row = connection.execute(query).fetchone()
    return f"SQL Server {row[0] if row else 'unknown'}"


def check_blob() -> str:
    """Write a blob, read it back and delete it."""
    service = BlobServiceClient.from_connection_string(os.environ["STORAGE_CONNECTION"])
    container = service.get_container_client(SMOKE_CONTAINER)
    if not container.exists():
        container.create_container()
    name = f"smoke-{uuid.uuid4()}.txt"
    payload = b"lifecycle hub smoke check"
    container.upload_blob(name, payload)
    read_back = container.download_blob(name).readall()
    container.delete_blob(name)
    if read_back != payload:
        raise RuntimeError("Blob content read back does not match what was written")
    return "Blob write and read OK"


def check_service_bus() -> str:
    """Send a marked message to the topic and receive it from one subscription.

    The message goes through the real topic. A dedicated ``smoke`` subscription
    filters on the ``smoke`` property so this check never takes real events,
    and the hub's consumers ignore the copies they receive.
    """
    marker = str(uuid.uuid4())
    topic = os.environ["LIFECYCLE_TOPIC"]
    with ServiceBusClient.from_connection_string(os.environ["SERVICEBUS_CONNECTION"]) as client:
        with client.get_topic_sender(topic) as sender:
            message = ServiceBusMessage(
                marker, message_id=marker, application_properties={"smoke": "true"}
            )
            sender.send_messages(message)
        receiver = client.get_subscription_receiver(topic, SMOKE_SUBSCRIPTION, max_wait_time=10)
        with receiver:
            for received in receiver:
                receiver.complete_message(received)
                if str(received) == marker:
                    return "Service Bus send and receive OK"
    raise RuntimeError("The smoke message was not received within 10 seconds")


def main() -> int:
    """Run every check and report each result."""
    failed = False
    checks = (("SQL", check_sql), ("Blob", check_blob), ("Service Bus", check_service_bus))
    for name, check in checks:
        try:
            print(f"[ OK ] {name}: {check()}")
        except Exception as error:  # noqa: BLE001 - report every failure, then exit non-zero
            failed = True
            print(f"[FAIL] {name}: {error}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
