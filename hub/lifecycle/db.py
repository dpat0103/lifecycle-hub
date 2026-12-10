"""SQL Server connections and locks for the hub.

Each unit of work opens a connection, commits if the block succeeds and rolls
back if it raises, so a failure never leaves half a change behind.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

import pyodbc

_DEADLOCK_SQLSTATE = "40001"


def is_deadlock(error: BaseException) -> bool:
    """Whether SQL Server chose this transaction as a deadlock victim (error 1205).

    The transaction was rolled back, so running it again is safe and usually works.
    """
    return (
        isinstance(error, pyodbc.Error) and bool(error.args) and error.args[0] == _DEADLOCK_SQLSTATE
    )


class LockTimeoutError(RuntimeError):
    """An application lock could not be taken in time."""


@contextmanager
def connect(connection_string: str) -> Iterator[pyodbc.Connection]:
    """Open a connection for one transaction: commit on success, roll back on error."""
    connection = pyodbc.connect(connection_string, autocommit=False, timeout=15)
    try:
        yield connection
        connection.commit()
    except BaseException:
        connection.rollback()
        raise
    finally:
        connection.close()


def acquire_lock(connection: pyodbc.Connection, resource: str, timeout_ms: int) -> None:
    """Take an exclusive SQL Server application lock for the current transaction.

    The lock is released when the transaction ends, including when the process
    dies and the connection drops, so a crash can never leave it held.

    Raises:
        LockTimeoutError: If the lock is not granted within ``timeout_ms``.
    """
    result = connection.execute(
        "SET NOCOUNT ON; DECLARE @result INT; "
        "EXEC @result = sp_getapplock @Resource = ?, @LockMode = 'Exclusive', "
        "@LockOwner = 'Transaction', @LockTimeout = ?; SELECT @result;",
        resource,
        timeout_ms,
    ).fetchone()
    if result is None or result[0] < 0:
        raise LockTimeoutError(f"could not take lock '{resource}' within {timeout_ms} ms")


@contextmanager
def held_lock(connection_string: str, resource: str, timeout_ms: int = 60_000) -> Iterator[None]:
    """Hold an application lock on its own connection for the duration of the block.

    Work inside the block uses other connections and commits independently; the
    lock only serializes callers that use the same ``resource`` name.
    """
    with connect(connection_string) as lock_connection:
        acquire_lock(lock_connection, resource, timeout_ms)
        yield
