"""HR row validation and nightly file parsing.

Every HR row, from the database or the nightly file, goes through the same
field checks. A row that fails is returned as a rejection with a reason a person
can act on; the rest of the batch carries on (AGENTS.md Section 8, one bad
record never blocks the batch).

The nightly file is CSV with a header row and one worker per record. Parsing
works on the file's text, so it stays free of I/O.

Values echoed into rejection reasons are shortened, so a hostile or corrupt row
can never be too long for the quarantine table and fail the batch that way.
"""

from __future__ import annotations

import csv
import io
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
_DATE_PATTERN = re.compile(r"^\d{4}-\d{2}-\d{2}$")
# hr_version and worker.version are SQL INT columns.
_MAX_VERSION = 2_147_483_647
_MAX_SHOWN_VALUE = 60
MAX_REASON_LENGTH = 1000
MAX_REJECTED_WORKER_ID_LENGTH = 100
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

    # SQL Server compares worker IDs case-insensitively (default collation), so the
    # hub normalises them to upper case to make Python agree with the database.
    # TODO(owner): confirm worker IDs are case-insensitive in the HR system.
    worker_id = value["worker_id"].upper()
    if worker_id and not _WORKER_ID_PATTERN.match(worker_id):
        problems.append(f"worker_id '{_shown(worker_id)}' must be 1-20 letters, digits, '-' or '_'")

    for name in ("first_name", "last_name"):
        if len(value[name]) > _MAX_NAME_LENGTH:
            problems.append(f"{name} is longer than {_MAX_NAME_LENGTH} characters")

    email = value["work_email"]
    if email and (len(email) > _MAX_EMAIL_LENGTH or not _EMAIL_PATTERN.match(email)):
        problems.append(f"work_email '{_shown(email)}' is not a valid email address")

    if value["department"] and value["department"] not in reference.departments:
        problems.append(f"unknown department '{_shown(value['department'])}'")
    if value["job_code"] and value["job_code"] not in reference.job_codes:
        problems.append(f"unknown job_code '{_shown(value['job_code'])}'")

    status: EmploymentStatus | None = None
    if value["employment_status"]:
        try:
            status = EmploymentStatus(value["employment_status"])
        except ValueError:
            allowed = ", ".join(s.value for s in EmploymentStatus)
            problems.append(
                f"employment_status '{_shown(value['employment_status'])}' is not one of {allowed}"
            )

    start_date = _parse_date("start_date", value["start_date"], problems)
    end_date = _parse_date("end_date", value["end_date"], problems)
    if start_date and end_date and end_date < start_date:
        problems.append("end_date is before start_date")
    if status is EmploymentStatus.TERMINATED and not value["end_date"]:
        problems.append("a terminated worker needs an end_date")

    version = 0
    if value["version"]:
        text = value["version"]
        # isdecimal alone accepts non-ASCII digits that int() may reject, and an
        # unbounded value would overflow the INT column at insert time.
        if text.isascii() and text.isdecimal() and 0 < int(text) <= _MAX_VERSION:
            version = int(text)
        else:
            problems.append(
                f"version '{_shown(text)}' must be a whole number from 1 to {_MAX_VERSION}"
            )

    manager = value["manager_worker_id"].upper() or None
    if manager is not None and manager == worker_id:
        problems.append("a worker cannot be their own manager")

    if problems or status is None or start_date is None:
        return "; ".join(problems)[:MAX_REASON_LENGTH]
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
        # fromisoformat also accepts forms such as 20260105; the file format is YYYY-MM-DD.
        if _DATE_PATTERN.match(text):
            return date.fromisoformat(text)
    except ValueError:
        pass
    problems.append(f"{name} '{_shown(text)}' is not a valid date (YYYY-MM-DD)")
    return None


def _shown(text: str) -> str:
    """Shorten a value for a rejection reason."""
    if len(text) <= _MAX_SHOWN_VALUE:
        return text
    return text[: _MAX_SHOWN_VALUE - 3] + "..."


def parse_hr_file(text: str, reference: ReferenceData) -> ValidationResult:
    """Parse and validate the text of a nightly HR file.

    Row numbers are the line in the file where a record starts, counting the
    header as line 1, so they match what a person sees in an editor. Quoted
    fields may contain commas and line breaks. Blank lines are ignored. An empty
    file, or one with only a header, is valid and has no rows.

    A worker ID that appears in more than one record is ambiguous: there is no way
    to know which record is right, so every copy is quarantined.

    Args:
        text: The whole file as text.
        reference: Valid department and job codes.

    Returns:
        The valid records and the rejected rows.
    """
    rows = _read_csv_records(text.lstrip("\ufeff"))
    if not rows:
        return ValidationResult(records=(), rejections=())

    header_number, header_raw, header_values = rows[0]
    header = [name.strip() for name in header_values]
    if sorted(header) != sorted(HR_FILE_COLUMNS):
        reason = "the header must have exactly these columns: " + ", ".join(HR_FILE_COLUMNS)
        rejection = RowRejection(header_number, None, header_raw, reason)
        return ValidationResult(records=(), rejections=(rejection,))

    worker_column = header.index("worker_id")
    lines_by_worker: dict[str, list[int]] = defaultdict(list)
    for number, _, values in rows[1:]:
        if len(values) > worker_column and values[worker_column].strip():
            lines_by_worker[values[worker_column].strip().upper()].append(number)

    records: list[WorkerRecord] = []
    rejections: list[RowRejection] = []
    for number, raw, values in rows[1:]:
        raw_worker_id = values[worker_column].strip().upper() if len(values) > worker_column else ""
        worker_id = raw_worker_id[:MAX_REJECTED_WORKER_ID_LENGTH] or None
        if raw_worker_id and len(lines_by_worker[raw_worker_id]) > 1:
            others = ", ".join(str(n) for n in lines_by_worker[raw_worker_id])
            reason = (
                f"worker_id '{_shown(raw_worker_id)}' appears on lines {others}; "
                "every copy is quarantined"
            )
            rejections.append(RowRejection(number, worker_id, raw, reason[:MAX_REASON_LENGTH]))
            continue
        if len(values) != len(header):
            reason = f"expected {len(header)} fields, found {len(values)}"
            rejections.append(RowRejection(number, worker_id, raw, reason))
            continue
        result = validate_fields(dict(zip(header, values, strict=True)), reference)
        if isinstance(result, WorkerRecord):
            records.append(result)
        else:
            rejections.append(RowRejection(number, worker_id, raw, result))
    return ValidationResult(records=tuple(records), rejections=tuple(rejections))


def _read_csv_records(text: str) -> list[tuple[int, str, list[str]]]:
    """Split CSV text into (first line number, raw text, values) per non-blank record."""
    lines = io.StringIO(text, newline="").readlines()
    reader = csv.reader(lines)
    records: list[tuple[int, str, list[str]]] = []
    previous_end = 0
    for values in reader:
        first_line = previous_end + 1
        previous_end = reader.line_num
        if not any(value.strip() for value in values):
            continue
        raw = "".join(lines[first_line - 1 : reader.line_num]).rstrip("\r\n")
        records.append((first_line, raw, values))
    return records
