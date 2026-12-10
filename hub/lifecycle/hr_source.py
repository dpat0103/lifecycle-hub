"""Reads the HR system of record (the ``hr`` database).

HR owns this database; the hub only reads it (ADR 0003). Rows come back as text
fields, the same shape as a nightly file row, so both sources go through one
validation path.
"""

from __future__ import annotations

import pyodbc

from core.validation import HR_FILE_COLUMNS, ReferenceData


class HrDatabaseReader:
    """Read-only access to the HR database."""

    def __init__(self, connection_string: str) -> None:
        """Read from the database at this ODBC connection string."""
        self._connection_string = connection_string

    def _connect(self) -> pyodbc.Connection:
        return pyodbc.connect(self._connection_string, autocommit=True, timeout=15, readonly=True)

    def reference_data(self) -> ReferenceData:
        """HR's valid department and job codes."""
        connection = self._connect()
        try:
            departments = {
                r[0] for r in connection.execute("SELECT department_code FROM dbo.department")
            }
            jobs = {r[0] for r in connection.execute("SELECT job_code FROM dbo.job")}
        finally:
            connection.close()
        return ReferenceData(frozenset(departments), frozenset(jobs))

    def worker_rows(self) -> list[dict[str, str]]:
        """Every worker as text fields keyed by the nightly file's column names."""
        connection = self._connect()
        try:
            rows = connection.execute(
                f"SELECT {', '.join(HR_FILE_COLUMNS)} FROM dbo.worker ORDER BY worker_id"
            ).fetchall()
        finally:
            connection.close()
        return [
            {
                column: "" if value is None else _text(value)
                for column, value in zip(HR_FILE_COLUMNS, row, strict=True)
            }
            for row in rows
        ]


def _text(value: object) -> str:
    isoformat = getattr(value, "isoformat", None)
    return str(isoformat()) if callable(isoformat) else str(value)
