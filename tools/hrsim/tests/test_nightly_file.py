"""The nightly HR file, including a contract test against the hub's parser.

The simulated HR system and the hub are separate systems that agree on a file
format. Parsing the simulator's output with the hub's own parser proves they
still agree, the same way SCIM contract tests protect the app boundary.
"""

from __future__ import annotations

import pytest

from core.validation import ReferenceData, parse_hr_file
from hrsim.nightly_file import BAD_ROW_KINDS, FILE_COLUMNS, build_nightly_file

REFERENCE = ReferenceData(frozenset({"ENG", "FIN"}), frozenset({"IC1", "MGR1"}))


def worker_row(worker_id: str, **changes: str) -> dict[str, str]:
    row = {
        "worker_id": worker_id,
        "first_name": "Avery",
        "last_name": "Stone, Jr.",
        "work_email": f"{worker_id.lower()}@example.test",
        "department": "ENG",
        "job_code": "IC1",
        "manager_worker_id": "",
        "employment_status": "active",
        "start_date": "2026-01-05",
        "end_date": "",
        "version": "3",
    }
    row.update(changes)
    return row


def test_file_starts_with_the_header_and_has_one_line_per_worker() -> None:
    text = build_nightly_file([worker_row("W000001"), worker_row("W000002")])
    lines = text.splitlines()
    assert lines[0] == ",".join(FILE_COLUMNS)
    assert len(lines) == 3


def test_hub_parses_every_worker_the_simulator_writes() -> None:
    rows = [
        worker_row("W000001"),
        worker_row("W000002", employment_status="terminated", end_date="2026-06-30"),
    ]
    result = parse_hr_file(build_nightly_file(rows), REFERENCE)
    assert result.rejections == ()
    assert [r.worker_id for r in result.records] == ["W000001", "W000002"]
    assert result.records[0].last_name == "Stone, Jr."


@pytest.mark.parametrize(
    ("kind", "reason"),
    [
        ("missing_field", "missing required field(s): last_name"),
        ("invalid_date", "start_date '2026-02-30' is not a valid date"),
        ("unknown_department", "unknown department 'XYZ'"),
        ("duplicate_worker_id", "every copy is quarantined"),
    ],
)
def test_each_bad_row_kind_is_quarantined_by_the_hub_and_the_rest_is_kept(
    kind: str, reason: str
) -> None:
    rows = [worker_row("W000001"), worker_row("W000002")]
    result = parse_hr_file(build_nightly_file(rows, [kind]), REFERENCE)
    assert all(reason in r.reason for r in result.rejections)
    assert result.rejections
    kept = {r.worker_id for r in result.records}
    assert "W000002" in kept


def test_every_bad_row_kind_at_once() -> None:
    text = build_nightly_file([worker_row("W000001"), worker_row("W000002")], BAD_ROW_KINDS)
    result = parse_hr_file(text, REFERENCE)
    assert [r.worker_id for r in result.records] == ["W000002"]
    assert len(result.rejections) == 5


def test_unknown_bad_row_kind_is_refused() -> None:
    with pytest.raises(ValueError, match="unknown bad row kind"):
        build_nightly_file([worker_row("W000001")], ["typo"])


def test_duplicate_needs_a_worker_to_repeat() -> None:
    with pytest.raises(ValueError):
        build_nightly_file([], ["duplicate_worker_id"])
