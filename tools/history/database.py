"""Write a generated history into a hub database made for it (ADR 0025).

Loading replaces everything in the database, so it refuses any database whose
name does not say it is a demo or test copy. The working hub is never touched.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Sequence
from datetime import datetime

import pyodbc

from core.roles import RoleMappingRule
from history.generate import History
from lifecycle import hub_store
from lifecycle.db import connect

_SAFE_SUFFIXES = ("_demo", "_test")
APP_NAME = "downstream-app"

# Children before parents, so no foreign key is left pointing at nothing.
_TABLES = (
    "reconciliation_finding", "reconciliation_run", "audit_entry", "provisioning_operation",
    "app_account", "lifecycle_event", "hr_ingest_rejection", "hr_ingest_batch", "person",
)  # fmt: skip

_FINDING_TYPES = (
    "orphan_account", "leaver_active", "role_drift", "missing_account", "directory_mismatch",
)  # fmt: skip


def read_policy(connection_string: str) -> tuple[int, list[RoleMappingRule]]:
    """The app's ID and the role mapping rules, which the migrations seed."""
    with connect(connection_string) as connection:
        row = connection.execute("SELECT app_id FROM dbo.app WHERE name = ?", APP_NAME).fetchone()
        if row is None:
            raise LookupError(f"the database has no app named {APP_NAME}")
        return int(row[0]), hub_store.load_rules(connection)


def replace_history(connection_string: str, history: History, app_id: int) -> None:
    """Replace the database's contents with ``history``, in one transaction.

    Raises:
        ValueError: If the database is not a demo or test copy.
    """
    with connect(connection_string) as connection:
        name = str(connection.execute("SELECT DB_NAME()").fetchval())
        if not name.endswith(_SAFE_SUFFIXES):
            raise ValueError(
                f"refusing to replace the data in '{name}': simulated history only goes "
                f"into a database whose name ends in {' or '.join(_SAFE_SUFFIXES)}"
            )
        for table in _TABLES:
            connection.execute(f"DELETE FROM dbo.{table}")
        _insert_all(connection, history, app_id)


def _insert_all(connection: pyodbc.Connection, history: History, app_id: int) -> None:
    _insert(
        connection, "person",
        "person_id, hr_worker_id, user_principal_name, given_name, family_name, status, "
        "department, job_code, hr_version",
        [
            (p.person_id, p.worker_id, p.email, p.first_name, p.last_name, p.status.value,
             p.department, p.job_code, p.version)
            for p in history.people
        ],
    )  # fmt: skip
    _insert(
        connection, "hr_ingest_batch",
        "batch_id, source, source_name, status, started_at, finished_at, rows_read, events_created",
        [
            (b.batch_id, "hr_database", "simulated history", "succeeded", _utc(b.started_at),
             _utc(b.finished_at), b.rows_read, b.events_created)
            for b in history.batches
        ],
        identity=False,
    )  # fmt: skip
    _insert(
        connection, "lifecycle_event",
        "event_id, person_id, event_type, source, batch_id, hr_version, detected_at, payload, "
        "idempotency_key, correlation_id, published_at",
        [
            (e.event_id, e.person_id, e.event_type.value, "hr_database", e.batch_id, e.version,
             _utc(e.detected_at), '{"simulated": true}', e.idempotency_key, e.correlation_id,
             _utc(e.detected_at))
            for e in history.events
        ],
    )  # fmt: skip
    _insert(
        connection, "provisioning_operation",
        "operation_id, origin, event_id, app_id, person_id, hr_version, action, status, "
        "attempt_count, last_error, correlation_id, created_at, updated_at, completed_at",
        [
            (o.operation_id, "reconciliation" if o.event_id is None else "event", o.event_id,
             app_id, o.person_id, o.version, o.action, o.status, o.attempts, o.error,
             o.correlation_id, _utc(o.created_at), _utc(o.completed_at), _utc(o.completed_at))
            for o in history.operations
        ],
    )  # fmt: skip
    _insert(
        connection, "reconciliation_run",
        "run_id, trigger_source, status, correlation_id, started_at, finished_at, error, "
        + ", ".join(f"{name}_count" for name in _FINDING_TYPES),
        [
            (r.run_id, "timer", r.status, r.correlation_id, _utc(r.started_at),
             _utc(r.finished_at), r.error, *(r.counts.get(name, 0) for name in _FINDING_TYPES))
            for r in history.runs
        ],
    )  # fmt: skip
    _insert(
        connection, "reconciliation_finding",
        "finding_id, run_id, last_seen_run_id, finding_type, subject_key, person_id, app_id, "
        "details, resolution, detected_at, resolved_at, resolution_note",
        [
            (f.finding_id, f.run_id, f.last_seen_run_id, f.finding_type, f.subject_key,
             f.person_id, app_id if f.in_app else None, json.dumps(f.details), f.resolution,
             _utc(f.detected_at), _utc(f.resolved_at) if f.resolved_at else None, f.note)
            for f in history.findings
        ],
    )  # fmt: skip
    _insert(
        connection, "app_account",
        "app_account_id, app_id, account_id, user_name, person_id, is_active, roles, last_seen_at",
        [
            (number, app_id, a.account_id, a.user_name, a.person_id, a.is_active,
             json.dumps(a.roles), _utc(a.last_seen_at))
            for number, a in enumerate(history.accounts, start=1)
        ],
    )  # fmt: skip


def _insert(
    connection: pyodbc.Connection,
    table: str,
    columns: str,
    rows: Iterable[Sequence[object]],
    *,
    identity: bool = True,
) -> None:
    """Insert rows with their own IDs, so the same history always gets the same IDs."""
    values = list(rows)
    if not values:
        return
    if identity:
        connection.execute(f"SET IDENTITY_INSERT dbo.{table} ON")
    marks = ", ".join("?" for _ in columns.split(","))
    connection.cursor().executemany(f"INSERT INTO dbo.{table} ({columns}) VALUES ({marks})", values)
    if identity:
        connection.execute(f"SET IDENTITY_INSERT dbo.{table} OFF")


def _utc(moment: datetime) -> datetime:
    """The UTC time without its zone, which is how the hub's DATETIME2 columns store it."""
    return moment.replace(tzinfo=None)
