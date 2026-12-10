"""HR ingest and provisioning against the hr_test and hub_test databases.

The SCIM app and Service Bus are replaced by in-memory fakes, so these tests
check the hub's own logic and SQL: change detection, the outbox, idempotency,
ordering, retries and dead-lettering.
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
from lifecycle import hub_store
from lifecycle.audit_writer import record_event
from lifecycle.directory import FakeDirectory
from lifecycle.directory_sync import link_person
from lifecycle.events import LifecycleEventMessage
from lifecycle.hr_source import HrDatabaseReader
from lifecycle.ingest import HrIngestService
from lifecycle.provisioner import Provisioner, ProvisioningRetryError
from tests.fakes import FakePublisher, FakeScimApp

pytestmark = pytest.mark.integration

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
    actions = HrActions(HrDatabase(hr_cs), FakeDirectoryFile(tmp_path / "dir.json"))
    actions.seed(8, seed=11)
    return actions


class Harness:
    def __init__(self, hub_cs: str, hr_cs: str) -> None:
        self.hub_cs = hub_cs
        self.publisher = FakePublisher()
        self.app = FakeScimApp()
        self.ingest = HrIngestService(hub_cs, HrDatabaseReader(hr_cs), self.publisher)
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


@pytest.fixture
def harness(hub_cs: str, hr_cs: str, hr: HrActions) -> Harness:
    return Harness(hub_cs, hr_cs)


def test_joiners_are_recorded_published_and_provisioned(harness: Harness, hr: HrActions) -> None:
    result = harness.ingest.run_database()
    employed = [w for w in hr.database.list_workers() if w.employment_status != "terminated"]
    assert result.status == "succeeded"
    assert result.events_created == len(employed) == result.events_published

    harness.deliver_all()
    for worker in employed:
        user = harness.app.by_external_id(worker.worker_id)
        assert user is not None and user.active and "app.user" in user.roles
    assert (
        harness.scalar("SELECT COUNT(*) FROM dbo.lifecycle_event WHERE published_at IS NULL") == 0
    )
    assert (
        harness.scalar(
            "SELECT COUNT(*) FROM dbo.provisioning_operation WHERE status <> 'succeeded'"
        )
        == 0
    )
    assert harness.scalar("SELECT COUNT(*) FROM dbo.app_account") == len(employed)


def test_a_second_run_without_changes_records_nothing(harness: Harness) -> None:
    harness.ingest.run_database()
    batches = harness.scalar("SELECT COUNT(*) FROM dbo.hr_ingest_batch")
    again = harness.ingest.run_database()
    assert again.status == "unchanged"
    assert harness.scalar("SELECT COUNT(*) FROM dbo.hr_ingest_batch") == batches


def test_redelivered_event_is_not_applied_twice(harness: Harness, hr: HrActions) -> None:
    harness.ingest.run_database()
    messages = harness.take_messages()
    for message in messages:
        harness.provisioner.handle(message, 1)
    writes = len(harness.app.writes())
    harness.provisioner.handle(messages[0], 2)
    assert len(harness.app.writes()) == writes
    assert (
        harness.scalar("SELECT COUNT(*) FROM dbo.audit_entry WHERE action = 'duplicate_skipped'")
        == 1
    )


def test_mover_changes_roles(harness: Harness, hr: HrActions) -> None:
    harness.ingest.run_database()
    harness.deliver_all()
    worker = next(
        w
        for w in hr.database.list_workers()
        if w.department != "FIN" and w.employment_status == "active"
    )
    hr.transfer(worker.worker_id, "FIN", "IC2")
    result = harness.ingest.run_database()
    assert result.events_created == 1
    [message] = harness.take_messages()
    assert message.event_type == "mover"
    harness.provisioner.handle(message, 1)
    user = harness.app.by_external_id(worker.worker_id)
    assert user is not None
    assert {"app.user", "reports.viewer", "reports.editor"} <= user.roles


def test_older_event_after_newer_one_is_skipped_as_stale(harness: Harness, hr: HrActions) -> None:
    harness.ingest.run_database()
    joiners = {m.person["hr_worker_id"]: m for m in harness.take_messages()}
    worker_id = sorted(joiners)[0]
    hr.terminate(worker_id)
    harness.ingest.run_database()
    [leaver] = harness.take_messages()

    harness.provisioner.handle(leaver, 1)  # v2 first: no account, nothing to deactivate
    harness.provisioner.handle(joiners[worker_id], 1)  # then the late v1 joiner
    assert harness.app.by_external_id(worker_id) is None
    assert (
        harness.scalar(
            "SELECT status FROM dbo.provisioning_operation o JOIN dbo.lifecycle_event e "
            "ON e.event_id = o.event_id WHERE e.idempotency_key = ?",
            joiners[worker_id].idempotency_key,
        )
        == "skipped"
    )


def test_app_outage_retries_then_dead_letters_then_recovers(
    harness: Harness, hr: HrActions
) -> None:
    harness.ingest.run_database()
    [message, *_] = harness.take_messages()
    harness.app.down = True

    with pytest.raises(ProvisioningRetryError):
        harness.provisioner.handle(message, delivery_count=1)
    assert harness.scalar("SELECT attempt_count FROM dbo.provisioning_operation") == 3
    assert harness.scalar("SELECT status FROM dbo.provisioning_operation") == "pending"

    with pytest.raises(ProvisioningRetryError):
        harness.provisioner.handle(message, delivery_count=3)
    assert harness.scalar("SELECT status FROM dbo.provisioning_operation") == "dead_lettered"

    harness.app.down = False
    connection = pyodbc.connect(harness.hub_cs, autocommit=True)
    try:
        assert hub_store.reset_operations_for_retry(connection, message.event_id) == 1
    finally:
        connection.close()
    harness.provisioner.handle(message, delivery_count=1)
    assert harness.scalar("SELECT status FROM dbo.provisioning_operation") == "succeeded"
    assert harness.app.by_external_id(message.person["hr_worker_id"]) is not None


def test_refused_change_fails_without_retrying(harness: Harness) -> None:
    harness.ingest.run_database()
    [message, *_] = harness.take_messages()
    harness.app.refuse_writes_with = 400
    harness.provisioner.handle(message, delivery_count=1)  # does not raise
    assert harness.scalar("SELECT status FROM dbo.provisioning_operation") == "failed"
    assert len(harness.app.writes()) == 1


def test_events_wait_in_the_outbox_while_service_bus_is_down(harness: Harness) -> None:
    harness.publisher.fail = True
    result = harness.ingest.run_database()
    assert result.events_created > 0 and result.events_published == 0
    harness.publisher.fail = False
    assert harness.ingest.publish_pending() == result.events_created


def test_file_with_bad_rows_quarantines_them(harness: Harness, hr: HrActions) -> None:
    good = hr.database.list_workers()[0].as_file_row()
    header = ",".join(good)
    lines = [
        header,
        ",".join(good.values()),
        ",".join({**good, "worker_id": "W777777", "department": "NOPE"}.values()),
        ",".join({**good, "worker_id": "W777778", "start_date": "2026-13-45"}.values()),
    ]
    result = harness.ingest.run_file("test.csv", "\n".join(lines).encode())
    assert result.status == "succeeded"
    assert (result.rows_read, result.rows_rejected, result.events_created) == (3, 2, 1)
    assert harness.scalar("SELECT COUNT(*) FROM dbo.hr_ingest_rejection") == 2


def test_file_that_is_not_text_fails_the_batch(harness: Harness) -> None:
    result = harness.ingest.run_file("bad.csv", b"\xff\xfe\x00bad")
    assert result.status == "failed"
    assert harness.scalar("SELECT status FROM dbo.hr_ingest_batch") == "failed"


def test_last_delivery_failing_for_any_reason_marks_operations_dead_lettered(
    harness: Harness,
) -> None:
    harness.ingest.run_database()
    [message, *_] = harness.take_messages()

    def broken_client(*_: object) -> FakeScimApp:
        raise RuntimeError("not a SCIM error")

    harness.provisioner._client_factory = broken_client  # type: ignore[assignment]
    with pytest.raises(RuntimeError):
        harness.provisioner.handle(message, delivery_count=1)
    assert harness.scalar("SELECT status FROM dbo.provisioning_operation") == "pending"
    with pytest.raises(RuntimeError):
        harness.provisioner.handle(message, delivery_count=3)
    assert harness.scalar("SELECT status FROM dbo.provisioning_operation") == "dead_lettered"
    assert "not a SCIM error" in str(
        harness.scalar("SELECT last_error FROM dbo.provisioning_operation")
    )


def test_audit_writer_records_each_event_once(harness: Harness) -> None:
    harness.ingest.run_database()
    [message, *_] = harness.take_messages()
    assert record_event(harness.hub_cs, message)
    assert not record_event(harness.hub_cs, message)
    assert (
        harness.scalar("SELECT COUNT(*) FROM dbo.audit_entry WHERE component = 'audit-writer'") == 1
    )


def test_directory_sync_links_the_person(harness: Harness, tmp_path: Path) -> None:
    harness.ingest.run_database()
    [message, *_] = harness.take_messages()
    directory = FakeDirectory(tmp_path / "dir.json")
    object_id = link_person(harness.hub_cs, directory, message)
    assert object_id is not None
    assert (
        harness.scalar(
            "SELECT entra_object_id FROM dbo.person WHERE hr_worker_id = ?",
            message.person["hr_worker_id"],
        )
        == object_id
    )
    link_person(harness.hub_cs, directory, message)  # linking again changes nothing
    assert (
        harness.scalar("SELECT COUNT(*) FROM dbo.audit_entry WHERE action = 'directory_linked'")
        == 1
    )


def test_a_duplicate_audit_entry_is_skipped_but_other_errors_are_not(harness: Harness) -> None:
    connection = harness.connect()
    try:
        assert hub_store.add_audit(connection, component="audit-writer", action="x", event_id=1)
        assert not hub_store.add_audit(connection, component="audit-writer", action="x", event_id=1)
        with pytest.raises(pyodbc.IntegrityError):
            # details must be JSON; the CHECK constraint refuses this
            connection.execute(
                "INSERT INTO dbo.audit_entry (component, action, details) VALUES ('t', 't', 'no')"
            )
    finally:
        connection.close()
