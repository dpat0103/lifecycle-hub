"""The database records history on update for the temporal tables (ADR 0004)."""

from __future__ import annotations

import uuid

import pyodbc
import pytest

pytestmark = pytest.mark.integration


def _unique_worker_id() -> str:
    return "T" + uuid.uuid4().hex[:12].upper()


def test_hr_worker_update_is_kept_in_history(hr_connection: pyodbc.Connection) -> None:
    worker_id = _unique_worker_id()
    hr_connection.execute(
        "INSERT INTO dbo.worker (worker_id, first_name, last_name, work_email, department, "
        "job_code, employment_status, start_date) "
        "VALUES (?, 'Test', 'Worker', ?, 'ENG', 'IC1', 'active', '2026-01-05')",
        worker_id,
        f"{worker_id.lower()}@example.test",
    )
    hr_connection.execute(
        "UPDATE dbo.worker SET department = 'FIN', version = version + 1 WHERE worker_id = ?",
        worker_id,
    )

    rows = hr_connection.execute(
        "SELECT department, version FROM dbo.worker FOR SYSTEM_TIME ALL "
        "WHERE worker_id = ? ORDER BY version",
        worker_id,
    ).fetchall()

    assert [(row.department, row.version) for row in rows] == [("ENG", 1), ("FIN", 2)]


def test_hub_person_update_is_kept_in_history(hub_connection: pyodbc.Connection) -> None:
    worker_id = _unique_worker_id()
    hub_connection.execute(
        "INSERT INTO dbo.person (hr_worker_id, user_principal_name, given_name, family_name, "
        "status, department, job_code, hr_version) "
        "VALUES (?, ?, 'Test', 'Person', 'active', 'ENG', 'IC1', 1)",
        worker_id,
        f"{worker_id.lower()}@example.test",
    )
    hub_connection.execute(
        "UPDATE dbo.person SET status = 'terminated', hr_version = 2 WHERE hr_worker_id = ?",
        worker_id,
    )

    rows = hub_connection.execute(
        "SELECT status FROM dbo.person FOR SYSTEM_TIME ALL WHERE hr_worker_id = ? "
        "ORDER BY hr_version",
        worker_id,
    ).fetchall()

    assert [row.status for row in rows] == ["active", "terminated"]


def test_idempotency_key_is_unique(hub_connection: pyodbc.Connection) -> None:
    worker_id = _unique_worker_id()
    batch_id = str(uuid.uuid4())
    hub_connection.execute(
        "INSERT INTO dbo.hr_ingest_batch (batch_id, source, source_name, status) "
        "VALUES (?, 'hr_database', 'test', 'succeeded')",
        batch_id,
    )
    person_id = hub_connection.execute(
        "INSERT INTO dbo.person (hr_worker_id, user_principal_name, given_name, family_name, "
        "status, department, job_code, hr_version) OUTPUT INSERTED.person_id "
        "VALUES (?, ?, 'Test', 'Person', 'active', 'ENG', 'IC1', 1)",
        worker_id,
        f"{worker_id.lower()}@example.test",
    ).fetchval()
    insert_event = (
        "INSERT INTO dbo.lifecycle_event (person_id, event_type, source, batch_id, hr_version, "
        "payload, idempotency_key, correlation_id) VALUES (?, 'joiner', 'hr_database', ?, 1, "
        "'{}', ?, NEWID())"
    )
    key = f"{worker_id}:joiner:v1"
    hub_connection.execute(insert_event, person_id, batch_id, key)

    with pytest.raises(pyodbc.IntegrityError):
        hub_connection.execute(insert_event, person_id, batch_id, key)
