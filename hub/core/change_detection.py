"""HR change detection by snapshot diff (ADR 0008).

Compares the workers an HR source reports now with the hub's last known state
and decides, per worker, whether the change is a joiner, mover, leaver or rehire
event, or only a record update with no effect on access.

Versions decide what is new (ADR 0006): a record whose version is not newer than
the hub's is stale or already seen and produces nothing. That is what makes it
safe to ingest the same change through both the database and the nightly file.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from enum import StrEnum

from core.model import EmploymentStatus, EventType, KnownPerson, WorkerRecord


class ChangeKind(StrEnum):
    """What a detected change means for access."""

    JOINER = "joiner"
    MOVER = "mover"
    LEAVER = "leaver"
    REHIRE = "rehire"
    RECORD_ONLY = "record_only"

    @property
    def event_type(self) -> EventType | None:
        """The lifecycle event to publish, or None when only the record changes."""
        return None if self is ChangeKind.RECORD_ONLY else EventType(self.value)


@dataclass(frozen=True)
class DetectedChange:
    """One worker whose HR record is newer than the hub's."""

    kind: ChangeKind
    record: WorkerRecord
    previous: KnownPerson | None


def detect_changes(
    records: Iterable[WorkerRecord], known: Mapping[str, KnownPerson]
) -> list[DetectedChange]:
    """Diff current HR records against the hub's known people.

    Rules, in order:

    * Not newer than the hub's version: nothing (stale or already seen).
    * Unknown worker who is employed: joiner. Unknown and terminated: record only.
    * Employed to terminated: leaver. Termination wins over any department or
      job change in the same version, because removing access comes first.
    * Terminated to employed: rehire, with the roles of the new department and job.
    * Employed, department or job code changed: mover.
    * Anything else, such as a name change or active to leave of absence:
      record only.

    A worker missing from ``records`` is never treated as a leaver; leaving is
    always an explicit HR status, so a partial file cannot terminate anyone.

    Args:
        records: Validated HR records from one source.
        known: The hub's people, keyed by HR worker ID.

    Returns:
        The changes, ordered by worker ID.

    Raises:
        ValueError: If a worker ID appears more than once. Callers must resolve
            duplicates first (the file parser quarantines them), because applying
            two versions of one worker in the wrong order would move state backwards.
    """
    ordered = sorted(records, key=lambda r: r.worker_id)
    for first, second in zip(ordered, ordered[1:], strict=False):
        if first.worker_id == second.worker_id:
            raise ValueError(f"worker {first.worker_id} appears more than once in one batch")

    changes: list[DetectedChange] = []
    for record in ordered:
        previous = known.get(record.worker_id)
        if previous is not None and record.version <= previous.hr_version:
            continue
        changes.append(DetectedChange(_classify(record, previous), record, previous))
    return changes


def _classify(record: WorkerRecord, previous: KnownPerson | None) -> ChangeKind:
    employed_now = record.employment_status.is_employed
    if previous is None:
        return ChangeKind.JOINER if employed_now else ChangeKind.RECORD_ONLY
    employed_before = previous.status.is_employed
    if employed_before and not employed_now:
        return ChangeKind.LEAVER
    if not employed_before and employed_now:
        return ChangeKind.REHIRE
    if employed_now and (
        record.department != previous.department or record.job_code != previous.job_code
    ):
        return ChangeKind.MOVER
    return ChangeKind.RECORD_ONLY


def known_person_from_record(record: WorkerRecord) -> KnownPerson:
    """The hub's view of a worker after it has taken in this record."""
    return KnownPerson(
        hr_worker_id=record.worker_id,
        given_name=record.first_name,
        family_name=record.last_name,
        user_principal_name=record.work_email,
        status=EmploymentStatus(record.employment_status),
        department=record.department,
        job_code=record.job_code,
        hr_version=record.version,
    )
