"""The nightly HR file: a CSV export of every worker, optionally with bad rows.

Bad rows exercise quarantine (scenario 6). Each kind of bad row uses a worker ID
that is not in HR, except ``duplicate_worker_id``, which repeats a real worker so
both copies are quarantined while every other row is processed.
"""

from __future__ import annotations

import csv
import io
from collections.abc import Iterable, Mapping, Sequence

FILE_COLUMNS: tuple[str, ...] = (
    "worker_id",
    "first_name",
    "last_name",
    "work_email",
    "department",
    "job_code",
    "manager_worker_id",
    "employment_status",
    "start_date",
    "end_date",
    "version",
)

BAD_ROW_KINDS: tuple[str, ...] = (
    "missing_field",
    "invalid_date",
    "unknown_department",
    "duplicate_worker_id",
)


def _bad_row(kind: str, number: int) -> dict[str, str]:
    worker_id = f"X{number:06d}"
    row = {
        "worker_id": worker_id,
        "first_name": "Bad",
        "last_name": f"Row{number}",
        "work_email": f"bad.row{number}@example.test",
        "department": "ENG",
        "job_code": "IC1",
        "manager_worker_id": "",
        "employment_status": "active",
        "start_date": "2026-01-05",
        "end_date": "",
        "version": "1",
    }
    if kind == "missing_field":
        row["last_name"] = ""
    elif kind == "invalid_date":
        row["start_date"] = "2026-02-30"
    elif kind == "unknown_department":
        row["department"] = "XYZ"
    else:
        raise ValueError(f"unknown bad row kind '{kind}'")
    return row


def build_nightly_file(workers: Sequence[Mapping[str, str]], bad_rows: Iterable[str] = ()) -> str:
    """Write workers, plus any requested bad rows, as nightly file text.

    Args:
        workers: Worker rows as column name to text value.
        bad_rows: Kinds from :data:`BAD_ROW_KINDS` to append, one row each.

    Returns:
        CSV text with a header row and Unix line endings.

    Raises:
        ValueError: For an unknown kind, or ``duplicate_worker_id`` with no workers.
    """
    rows = [dict(w) for w in workers]
    for number, kind in enumerate(bad_rows, start=1):
        if kind not in BAD_ROW_KINDS:
            raise ValueError(
                f"unknown bad row kind '{kind}'; choose from {', '.join(BAD_ROW_KINDS)}"
            )
        if kind == "duplicate_worker_id":
            if not workers:
                raise ValueError("duplicate_worker_id needs at least one worker to repeat")
            rows.append(dict(workers[0]))
        else:
            rows.append(_bad_row(kind, number))

    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(FILE_COLUMNS)
    for row in rows:
        writer.writerow([row.get(column, "") for column in FILE_COLUMNS])
    return buffer.getvalue()
