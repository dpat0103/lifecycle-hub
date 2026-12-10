"""Read-only queries behind the operator console.

Each function returns plain JSON-friendly values for one console view. They
only read, so the console can never change state except through the hub's
explicit operator endpoints (run ingest, run reconciliation, resend an event,
close a finding), which are audited.
"""

from __future__ import annotations

import contextlib
import json
from typing import Any

import pyodbc

_MAX_ROWS = 500


def _rows(cursor: pyodbc.Cursor) -> list[dict[str, Any]]:
    columns = [c[0] for c in cursor.description]
    return [_jsonable(dict(zip(columns, row, strict=True))) for row in cursor.fetchall()]


def _jsonable(row: dict[str, Any]) -> dict[str, Any]:
    for key, value in row.items():
        if isinstance(value, str) and key in _JSON_COLUMNS:
            with contextlib.suppress(ValueError):
                row[key] = json.loads(value)
        elif hasattr(value, "isoformat"):
            text = value.isoformat()
            row[key] = text + "Z" if "T" in text and not text.endswith("Z") else text
        elif key.endswith("correlation_id") and value is not None:
            row[key] = str(value).lower()
    return row


# Columns stored as JSON text, or built with FOR JSON, returned as parsed JSON.
_JSON_COLUMNS = frozenset({"payload", "detail", "details", "roles", "accounts", "operations"})


def _limit(limit: int | None) -> int:
    return max(1, min(limit or 100, _MAX_ROWS))


def overview(connection: pyodbc.Connection) -> dict[str, Any]:
    """Counts for the console's front page."""

    def grouped(sql: str) -> dict[str, int]:
        return {str(r[0]): int(r[1]) for r in connection.execute(sql).fetchall()}

    def scalar(sql: str) -> Any:
        row = connection.execute(sql).fetchone()
        return row[0] if row else None

    last_batch = _rows(
        connection.execute(
            "SELECT TOP 1 batch_id, source, source_name, status, started_at, finished_at, "
            "rows_read, rows_rejected, events_created, error FROM dbo.hr_ingest_batch "
            "ORDER BY started_at DESC"
        )
    )
    last_run = _rows(
        connection.execute(
            "SELECT TOP 1 run_id, trigger_source, status, started_at, finished_at, error "
            "FROM dbo.reconciliation_run ORDER BY run_id DESC"
        )
    )
    return {
        "people_by_status": grouped("SELECT status, COUNT(*) FROM dbo.person GROUP BY status"),
        "events_by_type": grouped(
            "SELECT event_type, COUNT(*) FROM dbo.lifecycle_event GROUP BY event_type"
        ),
        "events_last_24h": scalar(
            "SELECT COUNT(*) FROM dbo.lifecycle_event "
            "WHERE detected_at > DATEADD(HOUR, -24, SYSUTCDATETIME())"
        ),
        "unpublished_events": scalar(
            "SELECT COUNT(*) FROM dbo.lifecycle_event WHERE published_at IS NULL"
        ),
        "operations_by_status": grouped(
            "SELECT status, COUNT(*) FROM dbo.provisioning_operation GROUP BY status"
        ),
        "open_findings_by_type": grouped(
            "SELECT finding_type, COUNT(*) FROM dbo.reconciliation_finding "
            "WHERE resolution = 'open' GROUP BY finding_type"
        ),
        "rejections_last_24h": scalar(
            "SELECT COUNT(*) FROM dbo.hr_ingest_rejection "
            "WHERE received_at > DATEADD(HOUR, -24, SYSUTCDATETIME())"
        ),
        "last_batch": last_batch[0] if last_batch else None,
        "last_reconciliation": last_run[0] if last_run else None,
    }


def people(connection: pyodbc.Connection, search: str | None) -> list[dict[str, Any]]:
    """People the hub knows, with their account in each app."""
    pattern = f"%{search.strip()}%" if search and search.strip() else "%"
    return _rows(
        connection.execute(
            f"SELECT TOP ({_MAX_ROWS}) p.person_id, p.hr_worker_id, p.given_name, p.family_name, "
            "p.user_principal_name, p.status, p.department, p.job_code, p.hr_version, "
            "p.entra_object_id, p.updated_at, "
            "(SELECT a.name AS app, aa.account_id, aa.is_active, JSON_QUERY(aa.roles) AS roles, "
            # FOR JSON writes datetimes without a zone; mark them UTC like the other columns.
            "CONVERT(VARCHAR(33), aa.last_seen_at, 127) + 'Z' AS last_seen_at "
            "FROM dbo.app_account aa JOIN dbo.app a ON a.app_id = aa.app_id "
            "WHERE aa.person_id = p.person_id FOR JSON PATH) AS accounts "
            "FROM dbo.person p WHERE p.hr_worker_id LIKE ? OR p.given_name LIKE ? "
            "OR p.family_name LIKE ? OR p.user_principal_name LIKE ? OR p.department LIKE ? "
            "ORDER BY p.hr_worker_id",
            pattern,
            pattern,
            pattern,
            pattern,
            pattern,
        )  # fmt: skip
    )


def person_detail(connection: pyodbc.Connection, hr_worker_id: str) -> dict[str, Any] | None:
    """Everything the hub knows about one person: state, events, operations, audit, findings."""
    found = [
        p for p in people(connection, hr_worker_id) if p["hr_worker_id"] == hr_worker_id.upper()
    ]
    if not found:
        return None
    person = found[0]
    person["accounts"] = person["accounts"] or []
    person_id = person["person_id"]
    person["events"] = events(connection, person_id=person_id)
    person["operations"] = operations(connection, person_id=person_id)
    person["audit"] = _rows(
        connection.execute(
            "SELECT TOP (200) audit_id, occurred_at, component, action, correlation_id, "
            "app_id, event_id, details FROM dbo.audit_entry WHERE person_id = ? "
            "ORDER BY audit_id DESC",
            person_id,
        )
    )
    person["findings"] = findings(connection, None, person_id=person_id)
    person["history"] = _rows(
        connection.execute(
            "SELECT status, department, job_code, hr_version, valid_from, valid_to "
            "FROM dbo.person FOR SYSTEM_TIME ALL WHERE person_id = ? ORDER BY valid_from",
            person_id,
        )
    )
    return person


def events(
    connection: pyodbc.Connection, person_id: int | None = None, limit: int | None = None
) -> list[dict[str, Any]]:
    """Recent lifecycle events with a summary of their operations."""
    return _rows(
        connection.execute(
            f"SELECT TOP ({_limit(limit)}) e.event_id, e.event_type, e.idempotency_key, "
            "e.hr_version, e.source, e.detected_at, e.published_at, e.correlation_id, "
            "p.hr_worker_id, p.given_name, p.family_name, "
            "(SELECT o.status AS status, a.name AS app, o.action AS action "
            " FROM dbo.provisioning_operation o JOIN dbo.app a ON a.app_id = o.app_id "
            " WHERE o.event_id = e.event_id FOR JSON PATH) AS operations "
            "FROM dbo.lifecycle_event e JOIN dbo.person p ON p.person_id = e.person_id "
            "WHERE (? IS NULL OR e.person_id = ?) ORDER BY e.event_id DESC",
            person_id,
            person_id,
        )  # fmt: skip
    )


def operations(
    connection: pyodbc.Connection,
    status: str | None = None,
    person_id: int | None = None,
    limit: int | None = None,
) -> list[dict[str, Any]]:
    """Provisioning operations, newest first, optionally by status or person."""
    return _rows(
        connection.execute(
            f"SELECT TOP ({_limit(limit)}) o.operation_id, o.origin, o.event_id, e.event_type, "
            "e.idempotency_key, a.name AS app, p.hr_worker_id, o.hr_version, o.action, o.status, "
            "o.attempt_count, o.last_error, o.detail, o.correlation_id, o.created_at, "
            "o.updated_at, o.completed_at "
            "FROM dbo.provisioning_operation o JOIN dbo.app a ON a.app_id = o.app_id "
            "LEFT JOIN dbo.lifecycle_event e ON e.event_id = o.event_id "
            "LEFT JOIN dbo.person p ON p.person_id = o.person_id "
            "WHERE (? IS NULL OR o.status = ?) AND (? IS NULL OR o.person_id = ?) "
            "ORDER BY o.operation_id DESC",
            status,
            status,
            person_id,
            person_id,
        )  # fmt: skip
    )


def trace(connection: pyodbc.Connection, correlation_id: str) -> dict[str, Any]:
    """Every record that carries one correlation ID, in time order."""
    entries = _rows(
        connection.execute(
            "SELECT occurred_at AS at, 'audit' AS kind, component, action, event_id, "
            "app_id, details FROM dbo.audit_entry "
            "WHERE correlation_id = TRY_CAST(? AS UNIQUEIDENTIFIER) "
            "UNION ALL SELECT detected_at, 'event', 'hr-ingest', event_type, event_id, NULL, "
            "JSON_QUERY(CONCAT('{\"idempotency_key\":\"', idempotency_key, '\"}')) "
            "FROM dbo.lifecycle_event WHERE correlation_id = TRY_CAST(? AS UNIQUEIDENTIFIER) "
            "ORDER BY 1",
            correlation_id,
            correlation_id,
        )  # fmt: skip
    )
    ops = _rows(
        connection.execute(
            "SELECT o.operation_id, a.name AS app, o.action, o.status, o.attempt_count, "
            "o.last_error, o.detail FROM dbo.provisioning_operation o "
            "JOIN dbo.app a ON a.app_id = o.app_id "
            "WHERE o.correlation_id = TRY_CAST(? AS UNIQUEIDENTIFIER)",
            correlation_id,
        )
    )
    return {"correlation_id": correlation_id.lower(), "timeline": entries, "operations": ops}


def batches(connection: pyodbc.Connection, limit: int | None = None) -> list[dict[str, Any]]:
    """Recent ingest batches."""
    return _rows(
        connection.execute(
            f"SELECT TOP ({_limit(limit)}) batch_id, source, source_name, status, started_at, "
            "finished_at, rows_read, rows_rejected, events_created, error "
            "FROM dbo.hr_ingest_batch ORDER BY started_at DESC"
        )
    )


def rejections(connection: pyodbc.Connection, limit: int | None = None) -> list[dict[str, Any]]:
    """Recently quarantined rows with the batch they came from."""
    return _rows(
        connection.execute(
            f"SELECT TOP ({_limit(limit)}) r.rejection_id, r.batch_id, b.source, b.source_name, "
            "r.row_number, r.hr_worker_id, r.raw_row, r.reason, r.received_at "
            "FROM dbo.hr_ingest_rejection r JOIN dbo.hr_ingest_batch b ON b.batch_id = r.batch_id "
            "ORDER BY r.rejection_id DESC"
        )
    )


def findings(
    connection: pyodbc.Connection,
    resolution: str | None,
    person_id: int | None = None,
    limit: int | None = None,
) -> list[dict[str, Any]]:
    """Reconciliation findings, optionally by resolution or person."""
    return _rows(
        connection.execute(
            f"SELECT TOP ({_limit(limit)}) f.finding_id, f.finding_type, f.subject_key, "
            "a.name AS app, p.hr_worker_id, f.details, f.resolution, f.run_id, "
            "f.last_seen_run_id, f.detected_at, f.resolved_at, f.resolution_note "
            "FROM dbo.reconciliation_finding f LEFT JOIN dbo.app a ON a.app_id = f.app_id "
            "LEFT JOIN dbo.person p ON p.person_id = f.person_id "
            "WHERE (? IS NULL OR f.resolution = ?) AND (? IS NULL OR f.person_id = ?) "
            "ORDER BY CASE f.resolution WHEN 'open' THEN 0 ELSE 1 END, f.finding_id DESC",
            resolution,
            resolution,
            person_id,
            person_id,
        )  # fmt: skip
    )


def runs(connection: pyodbc.Connection, limit: int | None = None) -> list[dict[str, Any]]:
    """Recent reconciliation runs."""
    return _rows(
        connection.execute(
            f"SELECT TOP ({_limit(limit)}) run_id, trigger_source, status, correlation_id, "
            "started_at, finished_at, orphan_account_count, leaver_active_count, "
            "role_drift_count, missing_account_count, directory_mismatch_count, error "
            "FROM dbo.reconciliation_run ORDER BY run_id DESC"
        )
    )


def rules(connection: pyodbc.Connection) -> list[dict[str, Any]]:
    """The role mapping rules, by app and role."""
    return _rows(
        connection.execute(
            "SELECT r.rule_id, a.name AS app, r.app_role, r.department, r.job_code, r.priority, "
            "r.is_active FROM dbo.role_mapping_rule r JOIN dbo.app a ON a.app_id = r.app_id "
            "ORDER BY a.name, r.app_role, r.department, r.job_code"
        )
    )


def apps(connection: pyodbc.Connection) -> list[dict[str, Any]]:
    """The apps the hub provisions."""
    return _rows(
        connection.execute(
            "SELECT app_id, name, display_name, scim_base_url, is_active FROM dbo.app "
            "ORDER BY app_id"
        )
    )
