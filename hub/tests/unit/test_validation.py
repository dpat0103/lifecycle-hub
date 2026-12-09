"""HR row validation and nightly file parsing."""

from __future__ import annotations

from datetime import date

import pytest

from core.model import EmploymentStatus, WorkerRecord
from core.validation import (
    HR_FILE_COLUMNS,
    ReferenceData,
    parse_hr_file,
    validate_fields,
)

REFERENCE = ReferenceData(
    departments=frozenset({"ENG", "FIN", "SUP"}), job_codes=frozenset({"IC1", "MGR1"})
)
HEADER = ",".join(HR_FILE_COLUMNS)


def fields(**overrides: str) -> dict[str, str]:
    row = {
        "worker_id": "W000001",
        "first_name": "Avery",
        "last_name": "Stone",
        "work_email": "Avery.Stone@example.test",
        "department": "ENG",
        "job_code": "IC1",
        "manager_worker_id": "",
        "employment_status": "active",
        "start_date": "2026-01-05",
        "end_date": "",
        "version": "1",
    }
    row.update(overrides)
    return row


def line(**overrides: str) -> str:
    row = fields(**overrides)
    return ",".join(row[name] for name in HR_FILE_COLUMNS)


def test_valid_row_becomes_a_record_with_lower_case_email() -> None:
    record = validate_fields(fields(), REFERENCE)
    assert record == WorkerRecord(
        worker_id="W000001",
        first_name="Avery",
        last_name="Stone",
        work_email="avery.stone@example.test",
        department="ENG",
        job_code="IC1",
        manager_worker_id=None,
        employment_status=EmploymentStatus.ACTIVE,
        start_date=date(2026, 1, 5),
        end_date=None,
        version=1,
    )


@pytest.mark.parametrize(
    ("overrides", "reason"),
    [
        ({"first_name": ""}, "missing required field(s): first_name"),
        ({"department": "XYZ"}, "unknown department 'XYZ'"),
        ({"job_code": "CEO"}, "unknown job_code 'CEO'"),
        ({"start_date": "2026-13-01"}, "start_date '2026-13-01' is not a valid date"),
        ({"employment_status": "retired"}, "employment_status 'retired' is not one of"),
        ({"version": "0"}, "version '0' must be a whole number from 1 to"),
        ({"version": "abc"}, "version 'abc' must be a whole number from 1 to"),
        ({"version": "\u00b2"}, "must be a whole number from 1 to"),
        ({"version": "9999999999"}, "version '9999999999' must be a whole number from 1 to"),
        ({"start_date": "20260105"}, "start_date '20260105' is not a valid date"),
        ({"work_email": "not-an-email"}, "work_email 'not-an-email' is not a valid email"),
        ({"worker_id": "W 1"}, "worker_id 'W 1' must be"),
        ({"employment_status": "terminated"}, "a terminated worker needs an end_date"),
        ({"end_date": "2025-01-01"}, "end_date is before start_date"),
        ({"manager_worker_id": "W000001"}, "a worker cannot be their own manager"),
    ],
)
def test_invalid_rows_are_rejected_with_a_reason(overrides: dict[str, str], reason: str) -> None:
    result = validate_fields(fields(**overrides), REFERENCE)
    assert isinstance(result, str)
    assert reason in result


def test_every_problem_in_a_row_is_reported() -> None:
    result = validate_fields(fields(department="XYZ", start_date="bad"), REFERENCE)
    assert isinstance(result, str)
    assert "unknown department 'XYZ'" in result
    assert "start_date 'bad'" in result


def test_terminated_worker_with_end_date_is_valid() -> None:
    record = validate_fields(
        fields(employment_status="terminated", end_date="2026-06-30"), REFERENCE
    )
    assert isinstance(record, WorkerRecord)
    assert record.end_date == date(2026, 6, 30)


def test_file_with_valid_rows_parses_every_row() -> None:
    text = "\n".join([HEADER, line(), line(worker_id="W000002", work_email="b@example.test")])
    result = parse_hr_file(text, REFERENCE)
    assert [r.worker_id for r in result.records] == ["W000001", "W000002"]
    assert result.rejections == ()


def test_bad_rows_are_quarantined_and_the_rest_of_the_file_is_processed() -> None:
    text = "\n".join(
        [
            HEADER,
            line(),
            line(worker_id="W000002", work_email="b@example.test", department="XYZ"),
            line(worker_id="W000003", work_email="c@example.test", first_name=""),
            line(worker_id="W000004", work_email="d@example.test", start_date="2026-02-30"),
            line(worker_id="W000005", work_email="e@example.test"),
        ]
    )
    result = parse_hr_file(text, REFERENCE)
    assert [r.worker_id for r in result.records] == ["W000001", "W000005"]
    assert [(r.row_number, r.worker_id) for r in result.rejections] == [
        (3, "W000002"),
        (4, "W000003"),
        (5, "W000004"),
    ]
    assert "unknown department 'XYZ'" in result.rejections[0].reason
    assert result.rejections[0].raw_row == text.splitlines()[2]


def test_every_copy_of_a_duplicate_worker_id_is_quarantined() -> None:
    text = "\n".join(
        [HEADER, line(), line(worker_id="W000009", work_email="z@example.test"), line()]
    )
    result = parse_hr_file(text, REFERENCE)
    assert [r.worker_id for r in result.records] == ["W000009"]
    assert [r.row_number for r in result.rejections] == [2, 4]
    assert all("appears on lines 2, 4" in r.reason for r in result.rejections)


def test_row_with_wrong_number_of_fields_is_rejected() -> None:
    result = parse_hr_file(f"{HEADER}\nW1,Only,Three", REFERENCE)
    assert result.records == ()
    assert result.rejections[0].reason == f"expected {len(HR_FILE_COLUMNS)} fields, found 3"


def test_quoted_fields_with_commas_are_parsed() -> None:
    row = line(last_name='"Stone, Jr."')
    result = parse_hr_file(f"{HEADER}\n{row}", REFERENCE)
    assert result.records[0].last_name == "Stone, Jr."


@pytest.mark.parametrize("text", ["", "\n\n", HEADER, f"﻿{HEADER}\n\n"])
def test_empty_file_or_header_only_has_no_rows_and_no_rejections(text: str) -> None:
    result = parse_hr_file(text, REFERENCE)
    assert result.records == ()
    assert result.rejections == ()


def test_columns_may_come_in_any_order() -> None:
    reordered = list(reversed(HR_FILE_COLUMNS))
    row = fields()
    text = ",".join(reordered) + "\n" + ",".join(row[name] for name in reordered)
    result = parse_hr_file(text, REFERENCE)
    assert [r.worker_id for r in result.records] == ["W000001"]


def test_wrong_header_rejects_the_file_as_one_rejection() -> None:
    result = parse_hr_file("id,name\nW1,Avery", REFERENCE)
    assert result.records == ()
    assert len(result.rejections) == 1
    assert result.rejections[0].row_number == 1
    assert "header must have exactly these columns" in result.rejections[0].reason


def test_blank_lines_are_skipped_and_line_numbers_still_match_the_file() -> None:
    text = f"{HEADER}\n\n{line(department='XYZ')}\n"
    result = parse_hr_file(text, REFERENCE)
    assert result.rejections[0].row_number == 3


def test_worker_ids_are_normalised_to_upper_case() -> None:
    record = validate_fields(fields(worker_id="w000001", manager_worker_id="w000002"), REFERENCE)
    assert isinstance(record, WorkerRecord)
    assert record.worker_id == "W000001"
    assert record.manager_worker_id == "W000002"


def test_duplicates_that_differ_only_in_case_are_all_quarantined() -> None:
    text = "\n".join([HEADER, line(), line(worker_id="w000001")])
    result = parse_hr_file(text, REFERENCE)
    assert result.records == ()
    assert [r.row_number for r in result.rejections] == [2, 3]


def test_duplicate_whose_other_copy_is_malformed_is_still_quarantined() -> None:
    text = "\n".join([HEADER, line(), "W000001,Only,Three"])
    result = parse_hr_file(text, REFERENCE)
    assert result.records == ()
    assert len(result.rejections) == 2


def test_quoted_field_with_a_line_break_is_one_record_and_line_numbers_follow() -> None:
    multi_line = line(last_name='"Stone\nJr."')
    text = "\n".join([HEADER, multi_line, line(worker_id="W000002", department="XYZ")])
    result = parse_hr_file(text, REFERENCE)
    assert result.records[0].last_name == "Stone\nJr."
    assert result.rejections[0].row_number == 4


def test_long_values_are_shortened_so_quarantine_columns_never_overflow() -> None:
    long_value = "X" * 5000
    row = line(worker_id="W" + "9" * 500, department=long_value, job_code=long_value)
    result = parse_hr_file(f"{HEADER}\n{row}", REFERENCE)
    rejection = result.rejections[0]
    assert len(rejection.reason) <= 1000
    assert rejection.worker_id is not None
    assert len(rejection.worker_id) <= 100
