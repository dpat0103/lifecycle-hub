"""Connections to the *_test databases created by scripts/test-integration.ps1.

Each fixture skips its test when the connection setting is missing, so a plain
pytest run on a machine without the local stack still passes. ``harness`` gives
a hub wired to the test databases, with the SCIM app and Service Bus replaced
by in-memory fakes.
"""

from __future__ import annotations

import os
from collections.abc import Iterator
from pathlib import Path

import pyodbc
import pytest

from hrsim.actions import HrActions
from hrsim.directory import FakeDirectoryFile
from hrsim.hr_database import HrDatabase
from lifecycle.directory import FakeDirectory
from lifecycle.events import LifecycleEventMessage
from lifecycle.hr_source import HrDatabaseReader
from lifecycle.ingest import HrIngestService
from lifecycle.provisioner import Provisioner
from lifecycle.reconciler import Reconciler
from tests.fakes import FakePublisher, FakeScimApp


def _connect(setting: str) -> Iterator[pyodbc.Connection]:
    connection_string = os.environ.get(setting)
    if not connection_string:
        pytest.skip(f"{setting} is not set; run scripts/test-integration.ps1")
    connection = pyodbc.connect(connection_string, autocommit=True)
    try:
        yield connection
    finally:
        connection.close()


@pytest.fixture
def hr_connection() -> Iterator[pyodbc.Connection]:
    yield from _connect("TEST_HR_SQL_CONNECTION")


@pytest.fixture
def hub_connection() -> Iterator[pyodbc.Connection]:
    yield from _connect("TEST_HUB_SQL_CONNECTION")


_OPERATIONAL_TABLES = (
    "reconciliation_finding", "reconciliation_run", "audit_entry", "provisioning_operation",
    "app_account", "lifecycle_event", "hr_ingest_rejection", "hr_ingest_batch", "person",
)  # fmt: skip


@pytest.fixture
def hub_cs() -> Iterator[str]:
    connection_string = os.environ.get("TEST_HUB_SQL_CONNECTION")
    if not connection_string:
        pytest.skip("TEST_HUB_SQL_CONNECTION is not set; run scripts/test-integration.ps1")
    connection = pyodbc.connect(connection_string, autocommit=True)
    try:
        for table in _OPERATIONAL_TABLES:
            connection.execute(f"DELETE FROM dbo.{table}")
    finally:
        connection.close()
    yield connection_string


@pytest.fixture
def hr_cs() -> str:
    connection_string = os.environ.get("TEST_HR_SQL_CONNECTION")
    if not connection_string:
        pytest.skip("TEST_HR_SQL_CONNECTION is not set; run scripts/test-integration.ps1")
    return connection_string


@pytest.fixture
def hr(hr_cs: str, tmp_path: Path) -> HrActions:
    actions = HrActions(HrDatabase(hr_cs), FakeDirectoryFile(tmp_path / "directory.json"))
    actions.seed(8, seed=11)
    return actions


class Harness:
    def __init__(self, hub_cs: str, hr_cs: str, directory_path: Path) -> None:
        self.hub_cs = hub_cs
        self.publisher = FakePublisher()
        self.app = FakeScimApp()
        self.ingest = HrIngestService(hub_cs, HrDatabaseReader(hr_cs), self.publisher)
        self.reconciler = Reconciler(
            hub_cs, HrDatabaseReader(hr_cs), FakeDirectory(directory_path), self.app.client
        )
        self.provisioner = Provisioner(
            hub_cs, self.app.client, max_delivery_count=3, retry_delays_seconds=(0, 0),
            sleep=lambda _: None,
        )  # fmt: skip

    def take_messages(self) -> list[LifecycleEventMessage]:
        messages, self.publisher.messages = self.publisher.messages, []
        return messages

    def deliver_all(self) -> None:
        for message in self.take_messages():
            self.provisioner.handle(message, delivery_count=1)

    def connect(self) -> pyodbc.Connection:
        return pyodbc.connect(self.hub_cs, autocommit=True)

    def scalar(self, sql: str, *params: object) -> object:
        connection = self.connect()
        try:
            return connection.execute(sql, *params).fetchone()[0]
        finally:
            connection.close()

    def execute(self, sql: str, *params: object) -> None:
        connection = self.connect()
        try:
            connection.execute(sql, *params)
        finally:
            connection.close()


@pytest.fixture
def harness(hub_cs: str, hr_cs: str, hr: HrActions, tmp_path: Path) -> Harness:
    return Harness(hub_cs, hr_cs, tmp_path / "directory.json")
