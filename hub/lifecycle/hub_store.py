"""Reads and writes the hub database.

The only module that knows the hub's SQL. Every function takes an open
connection, so the caller decides what belongs in one transaction.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Any

import pyodbc

from core.model import EmploymentStatus, KnownPerson, WorkerRecord
from core.roles import RoleMappingRule
from core.validation import RowRejection

TERMINAL_OPERATION_STATUSES = frozenset({"succeeded", "skipped"})


@dataclass(frozen=True)
class AppRow:
    """A downstream app the hub provisions."""

    app_id: int
    name: str
    display_name: str
    scim_base_url: str


@dataclass(frozen=True)
class EventRow:
    """A recorded lifecycle event."""

    event_id: int
    person_id: int
    event_type: str
    source: str
    hr_version: int
    detected_at: str
    payload: dict[str, Any]
    idempotency_key: str
    correlation_id: str


@dataclass(frozen=True)
class OperationRow:
    """One provisioning operation."""

    operation_id: int
    status: str
    attempt_count: int


def load_known_people(connection: pyodbc.Connection) -> dict[str, KnownPerson]:
    """The hub's last known HR state for every person, keyed by HR worker ID."""
    rows = connection.execute(
        "SELECT hr_worker_id, given_name, family_name, user_principal_name, status, "
        "department, job_code, hr_version FROM dbo.person"
    ).fetchall()
    return {
        row.hr_worker_id: KnownPerson(
            hr_worker_id=row.hr_worker_id,
            given_name=row.given_name,
            family_name=row.family_name,
            user_principal_name=row.user_principal_name,
            status=EmploymentStatus(row.status),
            department=row.department,
            job_code=row.job_code,
            hr_version=row.hr_version,
        )
        for row in rows
    }


def upsert_person(connection: pyodbc.Connection, record: WorkerRecord) -> int:
    """Store a worker's latest HR state and return its person_id."""
    row = connection.execute(
        "UPDATE dbo.person SET given_name = ?, family_name = ?, user_principal_name = ?, "
        "status = ?, department = ?, job_code = ?, hr_version = ?, updated_at = SYSUTCDATETIME() "
        "OUTPUT INSERTED.person_id WHERE hr_worker_id = ?",
        record.first_name, record.last_name, record.work_email, record.employment_status.value,
        record.department, record.job_code, record.version, record.worker_id,
    ).fetchone()  # fmt: skip
    if row is not None:
        return int(row[0])
    row = connection.execute(
        "INSERT INTO dbo.person (hr_worker_id, given_name, family_name, user_principal_name, "
        "status, department, job_code, hr_version) OUTPUT INSERTED.person_id "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        record.worker_id, record.first_name, record.last_name, record.work_email,
        record.employment_status.value, record.department, record.job_code, record.version,
    ).fetchone()  # fmt: skip
    return int(row[0])


def load_rules(connection: pyodbc.Connection) -> list[RoleMappingRule]:
    """Every role mapping rule."""
    rows = connection.execute(
        "SELECT app_id, app_role, department, job_code, priority, is_active "
        "FROM dbo.role_mapping_rule"
    ).fetchall()
    return [
        RoleMappingRule(
            app_id=row.app_id,
            app_role=row.app_role,
            department=row.department,
            job_code=row.job_code,
            priority=row.priority,
            is_active=bool(row.is_active),
        )
        for row in rows
    ]


def load_active_apps(connection: pyodbc.Connection) -> list[AppRow]:
    """Every app the hub currently provisions."""
    rows = connection.execute(
        "SELECT app_id, name, display_name, scim_base_url FROM dbo.app WHERE is_active = 1 "
        "ORDER BY app_id"
    ).fetchall()
    return [AppRow(r.app_id, r.name, r.display_name, r.scim_base_url) for r in rows]


def start_batch(
    connection: pyodbc.Connection, batch_id: str, source: str, source_name: str
) -> None:
    """Record that an ingest run has started."""
    connection.execute(
        "INSERT INTO dbo.hr_ingest_batch (batch_id, source, source_name, status) "
        "VALUES (?, ?, ?, 'running')",
        batch_id, source, source_name[:400],
    )  # fmt: skip


def finish_batch(
    connection: pyodbc.Connection,
    batch_id: str,
    status: str,
    rows_read: int = 0,
    rows_rejected: int = 0,
    events_created: int = 0,
    error: str | None = None,
) -> None:
    """Record the outcome of an ingest run."""
    connection.execute(
        "UPDATE dbo.hr_ingest_batch SET status = ?, finished_at = SYSUTCDATETIME(), "
        "rows_read = ?, rows_rejected = ?, events_created = ?, error = ? WHERE batch_id = ?",
        status, rows_read, rows_rejected, events_created,
        error[:2000] if error else None, batch_id,
    )  # fmt: skip


def insert_rejections(
    connection: pyodbc.Connection,
    batch_id: str,
    rejections: Iterable[RowRejection],
    skip_already_seen_from_database: bool,
) -> int:
    """Quarantine rejected rows. Returns how many were stored.

    The HR database is read on every timer run, so an invalid row there would be
    quarantined again and again. With ``skip_already_seen_from_database`` a row
    already quarantined from the database with the same reason is not stored twice.
    """
    stored = 0
    for r in rejections:
        if skip_already_seen_from_database:
            seen = connection.execute(
                "SELECT TOP 1 1 FROM dbo.hr_ingest_rejection j JOIN dbo.hr_ingest_batch b "
                "ON b.batch_id = j.batch_id WHERE b.source = 'hr_database' "
                "AND j.raw_row = ? AND j.reason = ?",
                r.raw_row, r.reason,
            ).fetchone()  # fmt: skip
            if seen:
                continue
        connection.execute(
            "INSERT INTO dbo.hr_ingest_rejection "
            "(batch_id, row_number, hr_worker_id, raw_row, reason) VALUES (?, ?, ?, ?, ?)",
            batch_id, r.row_number, r.worker_id, r.raw_row, r.reason,
        )  # fmt: skip
        stored += 1
    return stored


def insert_event(
    connection: pyodbc.Connection,
    *,
    person_id: int,
    event_type: str,
    source: str,
    batch_id: str,
    hr_version: int,
    payload: dict[str, Any],
    idempotency_key: str,
    correlation_id: str,
) -> int | None:
    """Record a lifecycle event. Returns None when the idempotency key already exists."""
    row = connection.execute(
        "INSERT INTO dbo.lifecycle_event (person_id, event_type, source, batch_id, hr_version, "
        "payload, idempotency_key, correlation_id) OUTPUT INSERTED.event_id "
        "SELECT ?, ?, ?, ?, ?, ?, ?, ? WHERE NOT EXISTS "
        "(SELECT 1 FROM dbo.lifecycle_event WHERE idempotency_key = ?)",
        person_id, event_type, source, batch_id, hr_version, json.dumps(payload),
        idempotency_key, correlation_id, idempotency_key,
    ).fetchone()  # fmt: skip
    return int(row[0]) if row else None


_EVENT_COLUMNS = (
    "event_id, person_id, event_type, source, hr_version, "
    "CONVERT(NVARCHAR(33), detected_at, 127) AS detected_at, payload, idempotency_key, "
    "CAST(correlation_id AS NVARCHAR(36)) AS correlation_id"
)


def _event(row: pyodbc.Row) -> EventRow:
    return EventRow(
        event_id=int(row.event_id),
        person_id=row.person_id,
        event_type=row.event_type,
        source=row.source,
        hr_version=row.hr_version,
        detected_at=row.detected_at + "Z",
        payload=json.loads(row.payload),
        idempotency_key=row.idempotency_key,
        correlation_id=row.correlation_id.lower(),
    )


def get_event(connection: pyodbc.Connection, event_id: int) -> EventRow | None:
    """One lifecycle event, or None."""
    row = connection.execute(
        f"SELECT {_EVENT_COLUMNS} FROM dbo.lifecycle_event WHERE event_id = ?", event_id
    ).fetchone()
    return _event(row) if row else None


def unpublished_events(connection: pyodbc.Connection, limit: int = 100) -> list[EventRow]:
    """Events recorded but not yet accepted by Service Bus, oldest first."""
    rows = connection.execute(
        f"SELECT TOP (?) {_EVENT_COLUMNS} FROM dbo.lifecycle_event "
        "WHERE published_at IS NULL ORDER BY event_id",
        limit,
    ).fetchall()
    return [_event(r) for r in rows]


def mark_published(connection: pyodbc.Connection, event_ids: Sequence[int]) -> None:
    """Record that Service Bus accepted these events."""
    for event_id in event_ids:
        connection.execute(
            "UPDATE dbo.lifecycle_event SET published_at = SYSUTCDATETIME() "
            "WHERE event_id = ? AND published_at IS NULL",
            event_id,
        )


def ensure_operation(connection: pyodbc.Connection, event: EventRow, app_id: int) -> OperationRow:
    """The provisioning operation for this event and app, created if missing.

    The unique (event_id, app_id) index means a redelivered event finds the
    operation it already has instead of creating a second one.
    """
    row = connection.execute(
        "SELECT operation_id, status, attempt_count FROM dbo.provisioning_operation "
        "WHERE event_id = ? AND app_id = ?",
        event.event_id, app_id,
    ).fetchone()  # fmt: skip
    if row is not None:
        return OperationRow(int(row.operation_id), row.status, row.attempt_count)
    row = connection.execute(
        "INSERT INTO dbo.provisioning_operation (origin, event_id, app_id, person_id, hr_version, "
        "status, correlation_id) OUTPUT INSERTED.operation_id "
        "VALUES ('event', ?, ?, ?, ?, 'pending', ?)",
        event.event_id, app_id, event.person_id, event.hr_version, event.correlation_id,
    ).fetchone()  # fmt: skip
    return OperationRow(int(row[0]), "pending", 0)


def last_applied_version(connection: pyodbc.Connection, person_id: int, app_id: int) -> int | None:
    """The highest HR version successfully applied to this person in this app."""
    row = connection.execute(
        "SELECT MAX(hr_version) FROM dbo.provisioning_operation "
        "WHERE person_id = ? AND app_id = ? AND origin = 'event' AND status = 'succeeded'",
        person_id, app_id,
    ).fetchone()  # fmt: skip
    return int(row[0]) if row and row[0] is not None else None


def update_operation(
    connection: pyodbc.Connection,
    operation_id: int,
    *,
    status: str,
    attempt_count: int | None = None,
    action: str | None = None,
    last_error: str | None = None,
    detail: dict[str, Any] | None = None,
    completed: bool = False,
) -> None:
    """Record progress or the outcome of an operation."""
    connection.execute(
        "UPDATE dbo.provisioning_operation SET status = ?, "
        "attempt_count = COALESCE(?, attempt_count), action = COALESCE(?, action), "
        "last_error = ?, detail = COALESCE(?, detail), updated_at = SYSUTCDATETIME(), "
        "completed_at = CASE WHEN ? = 1 THEN SYSUTCDATETIME() ELSE completed_at END "
        "WHERE operation_id = ?",
        status, attempt_count, action, last_error[:2000] if last_error else None,
        json.dumps(detail) if detail is not None else None, 1 if completed else 0, operation_id,
    )  # fmt: skip


def insert_remediation_operation(
    connection: pyodbc.Connection,
    *,
    app_id: int,
    person_id: int | None,
    action: str,
    status: str,
    correlation_id: str,
    detail: dict[str, Any],
    last_error: str | None = None,
) -> int:
    """Record a change reconciliation made (or tried to make) in an app."""
    row = connection.execute(
        "INSERT INTO dbo.provisioning_operation (origin, app_id, person_id, action, status, "
        "attempt_count, last_error, detail, correlation_id, completed_at) "
        "OUTPUT INSERTED.operation_id "
        "VALUES ('reconciliation', ?, ?, ?, ?, 1, ?, ?, ?, SYSUTCDATETIME())",
        app_id, person_id, action, status, last_error, json.dumps(detail), correlation_id,
    ).fetchone()  # fmt: skip
    return int(row[0])


def upsert_app_account(
    connection: pyodbc.Connection,
    *,
    app_id: int,
    account_id: str,
    user_name: str,
    person_id: int | None,
    is_active: bool,
    roles: Iterable[str],
) -> None:
    """Store what the hub last observed about one account in one app."""
    roles_json = json.dumps(sorted(roles))
    updated = connection.execute(
        "UPDATE dbo.app_account SET user_name = ?, person_id = ?, is_active = ?, roles = ?, "
        "last_seen_at = SYSUTCDATETIME() WHERE app_id = ? AND account_id = ?",
        user_name, person_id, is_active, roles_json, app_id, account_id,
    ).rowcount  # fmt: skip
    if updated == 0:
        connection.execute(
            "INSERT INTO dbo.app_account (app_id, account_id, user_name, person_id, is_active, "
            "roles, last_seen_at) VALUES (?, ?, ?, ?, ?, ?, SYSUTCDATETIME())",
            app_id, account_id, user_name, person_id, is_active, roles_json,
        )  # fmt: skip


def person_ids_by_worker(connection: pyodbc.Connection) -> dict[str, int]:
    """person_id for every HR worker the hub knows."""
    rows = connection.execute("SELECT hr_worker_id, person_id FROM dbo.person").fetchall()
    return {r.hr_worker_id: r.person_id for r in rows}


def set_entra_object_id(
    connection: pyodbc.Connection, person_id: int, object_id: str | None
) -> bool:
    """Link a person to their directory account. Returns True if the link changed."""
    changed = connection.execute(
        "UPDATE dbo.person SET entra_object_id = ? "
        "WHERE person_id = ? AND ISNULL(entra_object_id, '') <> ISNULL(?, '')",
        object_id, person_id, object_id,
    ).rowcount  # fmt: skip
    return bool(changed)


def add_audit(
    connection: pyodbc.Connection,
    *,
    component: str,
    action: str,
    correlation_id: str | None = None,
    person_id: int | None = None,
    app_id: int | None = None,
    event_id: int | None = None,
    details: dict[str, Any] | None = None,
) -> bool:
    """Append to the audit trail. Returns False if the entry was a duplicate.

    The audit writer's delivery record is unique per event, so a redelivered event
    is recorded once; every other entry is simply appended.
    """
    try:
        connection.execute(
            "INSERT INTO dbo.audit_entry (correlation_id, component, action, person_id, app_id, "
            "event_id, details) VALUES (?, ?, ?, ?, ?, ?, ?)",
            correlation_id, component, action, person_id, app_id, event_id,
            json.dumps(details, default=str) if details is not None else None,
        )  # fmt: skip
    except pyodbc.IntegrityError as error:
        # Only a duplicate key means "already recorded"; any other integrity error
        # (a bad JSON value, say) is a real failure and must not be hidden.
        if not any(code in str(error) for code in _DUPLICATE_KEY_ERRORS):
            raise
        return False
    return True


_DUPLICATE_KEY_ERRORS = ("(2601)", "(2627)")


def dead_letter_pending_operations(connection: pyodbc.Connection, event_id: int, error: str) -> int:
    """Mark an event's still-pending operations dead-lettered. Returns how many.

    Used when the last delivery of a message fails, so the hub's record agrees
    with Service Bus, which is about to move the message to the dead-letter queue.
    """
    return int(
        connection.execute(
            "UPDATE dbo.provisioning_operation SET status = 'dead_lettered', last_error = ?, "
            "updated_at = SYSUTCDATETIME(), completed_at = SYSUTCDATETIME() "
            "WHERE event_id = ? AND status = 'pending'",
            error[:2000],
            event_id,
        ).rowcount  # fmt: skip
    )


def reset_operations_for_retry(connection: pyodbc.Connection, event_id: int) -> int:
    """Make an event's failed and dead-lettered operations pending again.

    Used when an operator sends an event again after fixing the cause. Operations
    that succeeded or were skipped stay as they are, so they are not repeated.
    """
    return int(
        connection.execute(
            "UPDATE dbo.provisioning_operation SET status = 'pending', completed_at = NULL, "
            "updated_at = SYSUTCDATETIME() "
            "WHERE event_id = ? AND status IN ('failed', 'dead_lettered')",
            event_id,
        ).rowcount
    )
