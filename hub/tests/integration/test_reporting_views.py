"""The reporting views return the numbers docs/metrics.md defines."""

from __future__ import annotations

import os
import uuid
from collections.abc import Iterator
from datetime import datetime
from typing import Any

import pyodbc
import pytest

pytestmark = pytest.mark.integration

AS_OF = datetime(2026, 6, 30, 6, 0)


class Hub:
    """Inserts just enough hub rows to check a view against."""

    def __init__(self, connection: pyodbc.Connection) -> None:
        self._connection = connection
        self.app_id = self.value("SELECT app_id FROM dbo.app WHERE name = 'downstream-app'")
        self.run_id = self.run("succeeded", datetime(2026, 6, 30, 5, 59), AS_OF)

    def value(self, sql: str, *params: object) -> Any:
        return self._connection.execute(sql, *params).fetchval()

    def rows(self, sql: str, *params: object) -> list[tuple[Any, ...]]:
        return [tuple(r) for r in self._connection.execute(sql, *params).fetchall()]

    def run(self, status: str, started: datetime, finished: datetime | None) -> int:
        return int(
            self.value(
                "INSERT INTO dbo.reconciliation_run (trigger_source, status, correlation_id, "
                "started_at, finished_at) OUTPUT INSERTED.run_id "
                "VALUES ('timer', ?, NEWID(), ?, ?)",
                status, started, finished,
            )
        )  # fmt: skip

    def person(self, worker_id: str = "W1", department: str = "ENG") -> int:
        return int(
            self.value(
                "INSERT INTO dbo.person (hr_worker_id, user_principal_name, given_name, "
                "family_name, status, department, job_code, hr_version) OUTPUT INSERTED.person_id "
                "VALUES (?, ?, 'Avery', 'Calder', 'active', ?, 'IC1', 1)",
                worker_id, f"{worker_id}@example.test", department,
            )
        )  # fmt: skip

    def finding(
        self, finding_type: str, detected: datetime, resolution: str = "open",
        resolved: datetime | None = None, person_id: int | None = None,
        in_app: bool = True, details: str = "{}",
    ) -> int:  # fmt: skip
        return int(
            self.value(
                "INSERT INTO dbo.reconciliation_finding (run_id, last_seen_run_id, finding_type, "
                "subject_key, person_id, app_id, details, resolution, detected_at, resolved_at) "
                "OUTPUT INSERTED.finding_id VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                self.run_id, self.run_id, finding_type, uuid.uuid4().hex, person_id,
                self.app_id if in_app else None, details, resolution, detected, resolved,
            )
        )  # fmt: skip

    def operation(self, status: str, person_id: int) -> int:
        return int(
            self.value(
                "INSERT INTO dbo.provisioning_operation (origin, app_id, person_id, status, "
                "correlation_id) OUTPUT INSERTED.operation_id "
                "VALUES ('reconciliation', ?, ?, ?, NEWID())",
                self.app_id, person_id, status,
            )
        )  # fmt: skip


@pytest.fixture
def hub(hub_cs: str) -> Iterator[Hub]:
    connection = pyodbc.connect(hub_cs, autocommit=True)
    try:
        yield Hub(connection)
    finally:
        connection.close()


@pytest.mark.parametrize(
    ("detected", "days", "band"),
    [
        (datetime(2026, 6, 30, 6, 0), 0, "0 to 7 days"),
        (datetime(2026, 6, 22, 6, 1), 7, "0 to 7 days"),
        (datetime(2026, 6, 22, 6, 0), 8, "8 to 30 days"),
        (datetime(2026, 5, 30, 6, 1), 30, "8 to 30 days"),
        (datetime(2026, 5, 30, 6, 0), 31, "Over 30 days"),
        (datetime(2026, 7, 1, 6, 0), 0, "0 to 7 days"),
    ],
)
def test_open_findings_age_to_the_last_successful_run(
    hub: Hub, detected: datetime, days: int, band: str
) -> None:
    # A later failed run saw nothing, so it must not move the as-of moment.
    hub.run("failed", datetime(2026, 7, 9), datetime(2026, 7, 9, 0, 1))
    hub.finding("orphan_account", detected)

    assert hub.rows("SELECT age_days, age_band FROM reporting.fact_finding") == [(days, band)]


def test_only_fixed_or_closed_findings_have_a_time_to_resolve(hub: Hub) -> None:
    detected, resolved = datetime(2026, 6, 1), datetime(2026, 6, 3, 12)
    hub.finding("role_drift", detected, "auto_remediated", resolved)
    hub.finding("orphan_account", detected, "manually_resolved", resolved)
    hub.finding("orphan_account", detected, "accepted", resolved)
    hub.finding("orphan_account", detected)

    rows = hub.rows(
        "SELECT finding_status, days_to_resolve, age_band FROM reporting.fact_finding "
        "ORDER BY finding_id"
    )

    assert rows == [
        ("Fixed automatically", 2.5, None),
        ("Closed later", 2.5, None),
        ("Accepted", None, None),
        ("Open", None, "8 to 30 days"),
    ]


def test_findings_without_an_app_or_a_person_still_join(hub: Hub) -> None:
    person_id = hub.person()
    hub.finding("orphan_account", datetime(2026, 6, 1))
    hub.finding("directory_mismatch", datetime(2026, 6, 1), person_id=person_id, in_app=False)

    rows = hub.rows(
        "SELECT f.finding_type, a.app_name, p.department FROM reporting.fact_finding f "
        "JOIN reporting.dim_app a ON a.app_key = f.app_key "
        "JOIN reporting.dim_person p ON p.person_key = f.person_key ORDER BY f.finding_id"
    )

    assert rows == [
        ("Orphan account", "Downstream App", "Unknown"),
        ("Directory mismatch", "Directory", "ENG"),
    ]


def test_people_with_the_same_name_stay_apart(hub: Hub) -> None:
    hub.person("W1")
    hub.person("W2")

    rows = hub.rows("SELECT person_name FROM reporting.dim_person ORDER BY person_key")

    assert [row[0] for row in rows] == ["Unknown", "Avery Calder (W1)", "Avery Calder (W2)"]


def test_summary_says_what_is_wrong(hub: Hub) -> None:
    day = datetime(2026, 6, 1)
    hub.finding(
        "role_drift", day, details='{"unexpected_roles": ["a.x", "b.y"], "missing_roles": []}'
    )
    hub.finding("role_drift", day, details='{"unexpected_roles": ["a.x"], "missing_roles": ["c"]}')
    hub.finding("missing_account", day, details='{"reason": "no account"}')
    hub.finding("orphan_account", day, details='{"user_name": "vendor@example.test"}')
    hub.finding("directory_mismatch", day, in_app=False, details='{"problem": "disabled"}')

    rows = hub.rows("SELECT summary FROM reporting.fact_finding ORDER BY finding_id")

    assert [row[0] for row in rows] == [
        "Unexpected: a.x, b.y",
        "Unexpected: a.x; Missing: c",
        "no account",
        "Account: vendor@example.test",
        "disabled",
    ]


def test_failed_and_dead_lettered_operations_count_as_failed(hub: Hub) -> None:
    person_id = hub.person()
    for status in ("pending", "succeeded", "failed", "dead_lettered", "skipped"):
        hub.operation(status, person_id)

    rows = hub.rows(
        "SELECT operation_status, is_failed FROM reporting.fact_provisioning_operation "
        "ORDER BY operation_id"
    )

    assert rows == [
        ("Pending", 0),
        ("Succeeded", 0),
        ("Failed", 1),
        ("Dead-lettered", 1),
        ("Skipped", 0),
    ]


def test_an_account_has_a_row_per_role_and_one_row_without_roles(hub: Hub) -> None:
    person_id = hub.person()
    for account, person, active, roles in (
        ("a1", person_id, 1, '["app.user", "crm.user"]'),
        ("a2", None, 0, "[]"),
    ):
        hub.value(
            "INSERT INTO dbo.app_account (app_id, account_id, user_name, person_id, is_active, "
            "roles, last_seen_at) OUTPUT INSERTED.app_account_id VALUES (?, ?, ?, ?, ?, ?, ?)",
            hub.app_id, account, f"{account}@example.test", person, active, roles, AS_OF,
        )  # fmt: skip

    rows = hub.rows(
        "SELECT user_name, account_status, role_name, IIF(person_key = 0, 1, 0) "
        "FROM reporting.fact_account_role ORDER BY user_name, role_name"
    )

    assert rows == [
        ("a1@example.test", "Active", "app.user", 0),
        ("a1@example.test", "Active", "crm.user", 0),
        ("a2@example.test", "Inactive", None, 1),
    ]


def test_calendar_covers_whole_months_without_gaps(hub: Hub) -> None:
    hub.finding("orphan_account", datetime(2026, 4, 17))

    rows = hub.rows(
        "SELECT MIN(date_key), MAX(date_key), COUNT(*), COUNT(DISTINCT date_key) "
        "FROM reporting.dim_date"
    )
    first, last, count, distinct = rows[0]

    assert (str(first), str(last)) == ("2026-04-01", "2026-06-30")
    assert count == distinct == 91


@pytest.fixture
def report_login(hub_cs: str) -> Iterator[pyodbc.Connection]:
    connection_string = os.environ.get("TEST_REPORTING_SQL_CONNECTION")
    if not connection_string:
        pytest.skip("TEST_REPORTING_SQL_CONNECTION is not set; run scripts/test-integration.ps1")
    connection = pyodbc.connect(connection_string, autocommit=True)
    try:
        yield connection
    finally:
        connection.close()


def test_the_report_login_reads_every_reporting_view(report_login: pyodbc.Connection) -> None:
    views = [
        row[0]
        for row in report_login.execute(
            "SELECT name FROM sys.views WHERE schema_id = SCHEMA_ID('reporting')"
        ).fetchall()
    ]

    assert len(views) == 9
    for view in views:
        report_login.execute(f"SELECT TOP 1 * FROM reporting.{view}").fetchall()


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT TOP 1 * FROM dbo.person",
        "SELECT TOP 1 * FROM dbo.audit_entry",
        "DELETE FROM reporting.fact_reconciliation_run",
    ],
)
def test_the_report_login_can_do_nothing_else(report_login: pyodbc.Connection, sql: str) -> None:
    with pytest.raises(pyodbc.Error, match="permission was denied"):
        report_login.execute(sql)
