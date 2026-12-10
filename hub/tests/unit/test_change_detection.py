"""HR change detection by snapshot diff (ADR 0008)."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace
from datetime import date

import pytest

from core.change_detection import (
    ChangeKind,
    DetectedChange,
    detect_changes,
    known_person_from_record,
)
from core.model import EmploymentStatus, EventType, KnownPerson, WorkerRecord

ACTIVE = EmploymentStatus.ACTIVE
LEAVE = EmploymentStatus.LEAVE
TERMINATED = EmploymentStatus.TERMINATED


def record(worker_id: str = "W1", version: int = 1, **changes: object) -> WorkerRecord:
    base = WorkerRecord(
        worker_id=worker_id,
        first_name="Avery",
        last_name="Stone",
        work_email=f"{worker_id.lower()}@example.test",
        department="ENG",
        job_code="IC1",
        manager_worker_id=None,
        employment_status=ACTIVE,
        start_date=date(2026, 1, 5),
        end_date=None,
        version=version,
    )
    return replace(base, **changes)  # type: ignore[arg-type]


def known(rec: WorkerRecord) -> dict[str, KnownPerson]:
    return {rec.worker_id: known_person_from_record(rec)}


def kinds(changes: Sequence[DetectedChange]) -> list[tuple[str, ChangeKind]]:
    return [(c.record.worker_id, c.kind) for c in changes]


def test_new_employed_worker_is_a_joiner() -> None:
    changes = detect_changes([record()], {})
    assert kinds(changes) == [("W1", ChangeKind.JOINER)]
    assert changes[0].previous is None
    assert changes[0].kind.event_type is EventType.JOINER


def test_new_worker_on_leave_is_a_joiner() -> None:
    assert kinds(detect_changes([record(employment_status=LEAVE)], {})) == [
        ("W1", ChangeKind.JOINER)
    ]


def test_new_worker_already_terminated_is_recorded_without_an_event() -> None:
    changes = detect_changes([record(employment_status=TERMINATED, end_date=date(2026, 3, 1))], {})
    assert kinds(changes) == [("W1", ChangeKind.RECORD_ONLY)]
    assert changes[0].kind.event_type is None


def test_department_change_is_a_mover() -> None:
    before = record()
    changes = detect_changes([record(version=2, department="FIN")], known(before))
    assert kinds(changes) == [("W1", ChangeKind.MOVER)]
    assert changes[0].previous is not None
    assert changes[0].previous.department == "ENG"


def test_job_change_is_a_mover() -> None:
    changes = detect_changes([record(version=2, job_code="MGR1")], known(record()))
    assert kinds(changes) == [("W1", ChangeKind.MOVER)]


def test_termination_is_a_leaver() -> None:
    after = record(version=2, employment_status=TERMINATED, end_date=date(2026, 6, 30))
    assert kinds(detect_changes([after], known(record()))) == [("W1", ChangeKind.LEAVER)]


def test_termination_and_transfer_in_the_same_version_is_a_leaver() -> None:
    after = record(
        version=2, employment_status=TERMINATED, end_date=date(2026, 6, 30), department="FIN"
    )
    assert kinds(detect_changes([after], known(record()))) == [("W1", ChangeKind.LEAVER)]


def test_return_after_termination_is_a_rehire() -> None:
    before = record(version=3, employment_status=TERMINATED, end_date=date(2026, 6, 30))
    after = record(version=4, department="SUP")
    changes = detect_changes([after], known(before))
    assert kinds(changes) == [("W1", ChangeKind.REHIRE)]
    assert changes[0].record.department == "SUP"


def test_two_department_changes_between_runs_are_one_mover_to_the_latest() -> None:
    before = record(version=1, department="ENG")
    latest = record(version=3, department="SUP")
    changes = detect_changes([latest], known(before))
    assert kinds(changes) == [("W1", ChangeKind.MOVER)]
    assert changes[0].record.department == "SUP"


def test_transfer_away_and_back_between_runs_is_only_a_record_update() -> None:
    before = record(version=1, department="ENG")
    back = record(version=3, department="ENG")
    assert kinds(detect_changes([back], known(before))) == [("W1", ChangeKind.RECORD_ONLY)]


def test_name_change_is_a_record_update_without_event() -> None:
    changes = detect_changes([record(version=2, last_name="Rivera")], known(record()))
    assert kinds(changes) == [("W1", ChangeKind.RECORD_ONLY)]


def test_active_to_leave_of_absence_keeps_access_and_is_a_record_update() -> None:
    changes = detect_changes([record(version=2, employment_status=LEAVE)], known(record()))
    assert kinds(changes) == [("W1", ChangeKind.RECORD_ONLY)]


def test_same_version_already_seen_produces_nothing() -> None:
    current = record(version=2, department="FIN")
    assert detect_changes([current], known(current)) == []


def test_stale_version_produces_nothing_even_if_values_differ() -> None:
    hub_state = record(version=5, employment_status=TERMINATED, end_date=date(2026, 6, 30))
    stale_file_row = record(version=4)
    assert detect_changes([stale_file_row], known(hub_state)) == []


def test_worker_missing_from_snapshot_is_not_a_leaver() -> None:
    assert detect_changes([], known(record())) == []


def test_rehire_transfer_and_termination_in_one_batch() -> None:
    hub = {
        **known(record("W1", version=2, employment_status=TERMINATED, end_date=date(2026, 1, 9))),
        **known(record("W2")),
        **known(record("W3")),
        **known(record("W4")),
    }
    batch = [
        record("W3", version=2, employment_status=TERMINATED, end_date=date(2026, 6, 30)),
        record("W1", version=3),
        record("W2", version=2, department="FIN"),
        record("W4", version=1),
        record("W5"),
    ]
    assert kinds(detect_changes(batch, hub)) == [
        ("W1", ChangeKind.REHIRE),
        ("W2", ChangeKind.MOVER),
        ("W3", ChangeKind.LEAVER),
        ("W5", ChangeKind.JOINER),
    ]


def test_empty_batch_produces_nothing() -> None:
    assert detect_changes([], {}) == []


def test_duplicate_worker_in_one_batch_is_refused() -> None:
    with pytest.raises(ValueError, match="appears more than once"):
        detect_changes([record(version=3), record(version=2)], known(record()))
