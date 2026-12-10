"""Reads and writes the simulated HR database (``hr``).

Every change increments the worker's version and stamps last_modified_at in the
same statement, which is what the hub relies on to order changes (ADR 0006).
"""

from __future__ import annotations

import os
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date
from typing import Any

import pyodbc

from hrsim.population import SyntheticWorker

WORKER_COLUMNS = (
    "worker_id, first_name, last_name, work_email, department, job_code, manager_worker_id, "
    "employment_status, start_date, end_date, version, last_modified_at"
)
_INSERT_WORKER = (
    "INSERT INTO dbo.worker (worker_id, first_name, last_name, work_email, department, job_code, "
    "manager_worker_id, employment_status, start_date, end_date) "
    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"
)


@dataclass(frozen=True)
class Worker:
    """A worker as stored in ``hr.worker``."""

    worker_id: str
    first_name: str
    last_name: str
    work_email: str
    department: str
    job_code: str
    manager_worker_id: str | None
    employment_status: str
    start_date: date
    end_date: date | None
    version: int
    last_modified_at: str

    def as_file_row(self) -> dict[str, str]:
        """The worker as text fields for the nightly file."""
        return {
            "worker_id": self.worker_id,
            "first_name": self.first_name,
            "last_name": self.last_name,
            "work_email": self.work_email,
            "department": self.department,
            "job_code": self.job_code,
            "manager_worker_id": self.manager_worker_id or "",
            "employment_status": self.employment_status,
            "start_date": self.start_date.isoformat(),
            "end_date": self.end_date.isoformat() if self.end_date else "",
            "version": str(self.version),
        }

    def as_json(self) -> dict[str, Any]:
        """The worker as JSON-friendly values for the simulator's web page."""
        row: dict[str, Any] = self.as_file_row()
        row["version"] = self.version
        row["last_modified_at"] = self.last_modified_at
        return row


class HrDatabase:
    """Access to the hr database for the simulated HR system."""

    def __init__(self, connection_string: str) -> None:
        """Connect lazily with this ODBC connection string."""
        self._connection_string = connection_string

    @classmethod
    def from_environment(cls) -> HrDatabase:
        """The database named by HR_SQL_CONNECTION."""
        return cls(os.environ["HR_SQL_CONNECTION"])

    @contextmanager
    def _connect(self) -> Iterator[pyodbc.Connection]:
        connection = pyodbc.connect(self._connection_string, autocommit=False, timeout=10)
        try:
            yield connection
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def reference_data(self) -> tuple[list[str], list[str]]:
        """Department codes and job codes, each sorted."""
        with self._connect() as connection:
            departments = [
                r[0]
                for r in connection.execute(
                    "SELECT department_code FROM dbo.department ORDER BY department_code"
                )
            ]
            jobs = [
                r[0] for r in connection.execute("SELECT job_code FROM dbo.job ORDER BY job_code")
            ]
        return departments, jobs

    def list_workers(self) -> list[Worker]:
        """Every worker, ordered by worker ID."""
        with self._connect() as connection:
            rows = connection.execute(
                f"SELECT {WORKER_COLUMNS} FROM dbo.worker ORDER BY worker_id"
            ).fetchall()
        return [_worker(row) for row in rows]

    def get_worker(self, worker_id: str) -> Worker | None:
        """One worker, or None."""
        with self._connect() as connection:
            row = connection.execute(
                f"SELECT {WORKER_COLUMNS} FROM dbo.worker WHERE worker_id = ?", worker_id
            ).fetchone()
        return _worker(row) if row else None

    def replace_population(self, workers: Sequence[SyntheticWorker]) -> None:
        """Delete every worker and insert ``workers`` in order, in one transaction."""
        with self._connect() as connection:
            connection.execute("DELETE FROM dbo.worker")
            for w in workers:
                connection.execute(_INSERT_WORKER, *_insert_values(w))

    def insert_worker(self, worker: SyntheticWorker) -> None:
        """Insert one new worker at version 1."""
        with self._connect() as connection:
            connection.execute(_INSERT_WORKER, *_insert_values(worker))

    def next_worker_number(self) -> int:
        """One more than the highest numeric worker ID in use."""
        with self._connect() as connection:
            row = connection.execute(
                "SELECT MAX(TRY_CAST(SUBSTRING(worker_id, 2, 19) AS INT)) FROM dbo.worker "
                "WHERE worker_id LIKE 'W%'"
            ).fetchone()
        return int(row[0] or 0) + 1

    def emails_in_use(self) -> set[str]:
        """Every work email in HR, lower case."""
        with self._connect() as connection:
            return {r[0].lower() for r in connection.execute("SELECT work_email FROM dbo.worker")}

    def update_worker(self, worker_id: str, **changes: object) -> Worker:
        """Change some fields of a worker and bump its version.

        Raises:
            LookupError: If the worker does not exist.
        """
        allowed = {
            "department",
            "job_code",
            "employment_status",
            "start_date",
            "end_date",
            "first_name",
            "last_name",
            "manager_worker_id",
        }
        unknown = set(changes) - allowed
        if unknown:
            raise ValueError(f"cannot change {', '.join(sorted(unknown))}")
        assignments = ", ".join(f"{name} = ?" for name in changes)
        with self._connect() as connection:
            updated = connection.execute(
                f"UPDATE dbo.worker SET {assignments}, version = version + 1, "
                "last_modified_at = SYSUTCDATETIME() WHERE worker_id = ?",
                *changes.values(),
                worker_id,
            ).rowcount
        if updated == 0:
            raise LookupError(f"worker {worker_id} does not exist")
        worker = self.get_worker(worker_id)
        if worker is None:
            raise LookupError(f"worker {worker_id} disappeared during the update")
        return worker


def _insert_values(w: SyntheticWorker) -> tuple[object, ...]:
    return (
        w.worker_id, w.first_name, w.last_name, w.work_email, w.department, w.job_code,
        w.manager_worker_id, w.employment_status, w.start_date, w.end_date,
    )  # fmt: skip


def _worker(row: pyodbc.Row) -> Worker:
    return Worker(
        worker_id=row.worker_id,
        first_name=row.first_name,
        last_name=row.last_name,
        work_email=row.work_email,
        department=row.department,
        job_code=row.job_code,
        manager_worker_id=row.manager_worker_id,
        employment_status=row.employment_status,
        start_date=_as_date(row.start_date),
        end_date=_as_date(row.end_date) if row.end_date else None,
        version=row.version,
        last_modified_at=str(row.last_modified_at),
    )


def _as_date(value: object) -> date:
    if isinstance(value, date):
        return value
    return date.fromisoformat(str(value))
