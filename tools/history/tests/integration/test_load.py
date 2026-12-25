"""Loading simulated history into a database, and refusing the wrong one."""

from __future__ import annotations

import os
from collections.abc import Iterator
from datetime import date

import pyodbc
import pytest

from history.database import read_policy, replace_history
from history.generate import History, HistoryOptions, generate_history

pytestmark = pytest.mark.integration


@pytest.fixture
def hub_cs() -> str:
    connection_string = os.environ.get("TEST_HUB_SQL_CONNECTION")
    if not connection_string:
        pytest.skip("TEST_HUB_SQL_CONNECTION is not set; run scripts/test-integration.ps1")
    return connection_string


@pytest.fixture
def cursor(hub_cs: str) -> Iterator[pyodbc.Cursor]:
    connection = pyodbc.connect(hub_cs, autocommit=True)
    try:
        yield connection.cursor()
    finally:
        connection.close()


def _load(hub_cs: str) -> History:
    app_id, rules = read_policy(hub_cs)
    history = generate_history(HistoryOptions(end=date(2026, 12, 24), people=80), rules, app_id)
    replace_history(hub_cs, history, app_id)
    return history


def test_the_whole_history_reaches_the_reporting_views(hub_cs: str, cursor: pyodbc.Cursor) -> None:
    history = _load(hub_cs)

    def count(sql: str) -> int:
        return int(cursor.execute(sql).fetchval())

    assert count("SELECT COUNT(*) FROM reporting.fact_finding") == len(history.findings)
    assert count("SELECT COUNT(*) FROM reporting.fact_lifecycle_event") == len(history.events)
    assert count("SELECT COUNT(*) FROM reporting.fact_provisioning_operation") == len(
        history.operations
    )
    assert count("SELECT COUNT(*) FROM reporting.fact_reconciliation_run") == len(history.runs)
    assert count("SELECT COUNT(DISTINCT account_key) FROM reporting.fact_account_role") == len(
        history.accounts
    )


def test_loading_twice_gives_identical_rows(hub_cs: str, cursor: pyodbc.Cursor) -> None:
    def snapshot() -> list[tuple[object, ...]]:
        rows = cursor.execute("SELECT * FROM reporting.fact_finding ORDER BY finding_id").fetchall()
        return [tuple(row) for row in rows]

    _load(hub_cs)
    first = snapshot()
    _load(hub_cs)

    assert first
    assert snapshot() == first


def test_a_working_database_is_refused(hub_cs: str) -> None:
    app_id, rules = read_policy(hub_cs)
    history = generate_history(HistoryOptions(end=date(2026, 12, 24), people=80), rules, app_id)

    with pytest.raises(ValueError, match="refusing to replace"):
        replace_history(hub_cs.replace("Database=hub_test", "Database=master"), history, app_id)
