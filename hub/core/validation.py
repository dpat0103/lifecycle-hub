"""HR row validation and nightly file parsing.

Every HR row, from the database or the nightly file, goes through the same
field checks. A row that fails is returned as a rejection with a reason a person
can act on; the rest of the batch carries on (AGENTS.md Section 8, one bad
record never blocks the batch).

The nightly file is CSV with a header row and one worker per line. Parsing works
on the file's text, so it stays free of I/O.
"""

from __future__ import annotations

import csv
import re
from collections import defaultdict
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date

from core.model import EmploymentStatus, WorkerRecord

HR_FILE_COLUMNS: tuple[str, ...] = (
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

REQUIRED_FIELDS: tuple[str, ...] = (
    "worker_id",
    "first_name",
    "last_name",
    "work_email",
    "department",
    "job_code",
    "employment_status",
    "start_date",
    "version",
)

_WORKER_ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]{1,20}$")
_EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_MAX_NAME_LENGTH = 100
_MAX_EMAIL_LENGTH = 256


@dataclass(frozen=True)
class ReferenceData:
    """HR's own lists of valid department and job codes."""

    departments: frozenset[str]
    job_codes: frozenset[str]


@dataclass(frozen=True)
class RowRejection:
    """A row that failed validation, kept for quarantine in ``hr_ingest_rejection``."""

    row_number: int
    worker_id: str | None
    raw_row: str
    reason: str


@dataclass(frozen=True)
class ValidationResult:
    """The valid records and the rejected rows of one batch."""

    records: tuple[WorkerRecord, ...]
    rejections: tuple[RowRejection, ...]


def validate_fields(fields: Mapping[str, str], reference: ReferenceData) -> WorkerRecord | str:
    """Validate one HR row given as text fields.

    Args:
        fields: Field name to raw text value. Missing keys count as empty.
        reference: Valid department and job codes.

    Returns:
        The validated record, or a reason describing every problem found,
        separated by semicolons.
    """
    value = {name: (fields.get(name) or "").strip() for name in HR_FILE_COLUMNS}
    problems: list[str] = []

    missing = [name for name in REQUIRED_FIELDS if not value[name]]
    if missing:
        problems.append("missing required field(s): " + ", ".join(missing))

    worker_id = value["worker_id"]
    if worker_id and not _WORKER_ID_PATTERN.match(worker_id):
        problems.append(f"worker_id '{worker_id}' must be 1-20 letters, digits, '-' or '_'")

    for name in ("first_name", "last_name"):
        if len(value[name]) > _MAX_NAME_LENGTH:
            problems.append(f"{name} is longer than {_MAX_NAME_LENGTH} characters")

    email = value["work_email"]
    if email and (len(email) > _MAX_EMAIL_LENGTH or not _EMAIL_PATTERN.match(email)):
        problems.append(f"work_email '{email}' is not a valid email address")

    if value["department"] and value["department"] not in reference.departments:
        problems.append(f"unknown department '{value['department']}'")
    if value["job_code"] and value["job_code"] not in reference.job_codes:
        problems.append(f"unknown job_code '{value['job_code']}'")

    status: EmploymentStatus | None = None
    if value["employment_status"]:
        try:
            status = EmploymentStatus(value["employment_status"])
        except ValueError:
            allowed = ", ".join(s.value for s in EmploymentStatus)
            problems.append(
                f"employment_status '{value['employment_status']}' is not one of {allowed}"
            )

    start_date = _parse_date("start_date", value["start_date"], problems)
    end_date = _parse_date("end_date", value["end_date"], problems)
    if start_date and end_date and end_date < start_date:
        problems.append("end_date is before start_date")
    if status is EmploymentStatus.TERMINATED and not value["end_date"]:
        problems.append("a terminated worker needs an end_date")

    version = 0
    if value["version"]:
        if value["version"].isdigit() and int(value["version"]) > 0:
            version = int(value["version"])
        else:
            problems.append(f"version '{value['version']}' must be a positive whole number")

    manager = value["manager_worker_id"] or None
    if manager is not None and manager == worker_id:
        problems.append("a worker cannot be their own manager")

    if problems or status is None or start_date is None:
        return "; ".join(problems)
    return WorkerRecord(
        worker_id=worker_id,
        first_name=value["first_name"],
        last_name=value["last_name"],
        work_email=email.lower(),
        department=value["department"],
        job_code=value["job_code"],
        manager_worker_id=manager,
        employment_status=status,
        start_date=start_date,
        end_date=end_date,
        version=version,
    )


def _parse_date(name: str, text: str, problems: list[str]) -> date | None:
    if not text:
        return None
    try:
        return date.fromisoformat(text)
    except ValueError:
        problems.append(f"{name} '{text}' is not a valid date (YYYY-MM-DD)")
        return None


def parse_hr_file(text: str, reference: ReferenceData) -> ValidationResult:
    """Parse and validate the text of a nightly HR file.

    Row numbers are line numbers in the file, counting the header as line 1, so
    they match what a person sees in an editor. Blank lines are ignored. An empty
    file, or one with only a header, is valid and has no rows.

    A worker ID that appears on more than one line is ambiguous: there is no way
    to know which line is right, so every copy is quarantined.

    Args:
        text: The whole file as text.
        reference: Valid department and job codes.

    Returns:
        The valid records and the rejected rows.
    """
    lines = text.lstrip("﻿").splitlines()
    numbered = [(number, line) for number, line in enumerate(lines, start=1) if line.strip()]
    if not numbered:
        return ValidationResult(records=(), rejections=())

    header_number, header_line = numbered[0]
    header = [name.strip() for name in _split_csv_line(header_line)]
    if sorted(header) != sorted(HR_FILE_COLUMNS):
        reason = "the header must have exactly these columns: " + ", ".join(HR_FILE_COLUMNS)
        rejection = RowRejection(header_number, None, header_line, reason)
        return ValidationResult(records=(), rejections=(rejection,))

    parsed: list[tuple[int, str, list[str]]] = [
        (number, line, _split_csv_line(line)) for number, line in numbered[1:]
    ]
    rows_by_worker: dict[str, list[int]] = defaultdict(list)
    worker_column = header.index("worker_id")
    for number, _, values in parsed:
        if len(values) == len(header) and values[worker_column].strip():
            rows_by_worker[values[worker_column].strip()].append(number)

    records: list[WorkerRecord] = []
    rejections: list[RowRejection] = []
    for number, line, values in parsed:
        if len(values) != len(header):
            reason = f"expected {len(header)} fields, found {len(values)}"
            rejections.append(RowRejection(number, None, line, reason))
            continue
        fields = dict(zip(header, values, strict=True))
        worker_id = fields["worker_id"].strip() or None
        if worker_id is not None and len(rows_by_worker[worker_id]) > 1:
            others = ", ".join(str(n) for n in rows_by_worker[worker_id])
            reason = f"worker_id '{worker_id}' appears on lines {others}; every copy is quarantined"
            rejections.append(RowRejection(number, worker_id, line, reason))
            continue
        result = validate_fields(fields, reference)
        if isinstance(result, WorkerRecord):
            records.append(result)
        else:
            rejections.append(RowRejection(number, worker_id, line, result))
    return ValidationResult(records=tuple(records), rejections=tuple(rejections))


def _split_csv_line(line: str) -> list[str]:
    return next(csv.reader([line]), [])
