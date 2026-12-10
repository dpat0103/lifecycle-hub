"""Connections to the *_test databases created by scripts/test-integration.ps1.

Each fixture skips its test when the connection setting is missing, so a plain
pytest run on a machine without the local stack still passes.
"""

from __future__ import annotations

import os
from collections.abc import Iterator

import pyodbc
import pytest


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
