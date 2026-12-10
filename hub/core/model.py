"""Domain values shared by the pure lifecycle logic.

These are plain, immutable values with no I/O, so every rule in ``core`` can be
tested by building them directly. The hub's I/O code converts database rows,
file rows and SCIM resources into these types and back.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from enum import StrEnum


class EmploymentStatus(StrEnum):
    """Employment status as HR states it."""

    ACTIVE = "active"
    LEAVE = "leave"
    TERMINATED = "terminated"

    @property
    def is_employed(self) -> bool:
        """Whether the person still works here and should keep access.

        A leave of absence counts as employed (ADR 0008 leaves this for the owner
        to confirm).
        """
        # TODO(owner): confirm that a worker on leave keeps access (ADR 0008).
        return self is not EmploymentStatus.TERMINATED


class EventType(StrEnum):
    """The lifecycle moments that change what access a person needs."""

    JOINER = "joiner"
    MOVER = "mover"
    LEAVER = "leaver"
    REHIRE = "rehire"


@dataclass(frozen=True)
class WorkerRecord:
    """One worker as an HR source reports it, already validated."""

    worker_id: str
    first_name: str
    last_name: str
    work_email: str
    department: str
    job_code: str
    manager_worker_id: str | None
    employment_status: EmploymentStatus
    start_date: date
    end_date: date | None
    version: int


@dataclass(frozen=True)
class KnownPerson:
    """The hub's last known HR state for one worker."""

    hr_worker_id: str
    given_name: str
    family_name: str
    user_principal_name: str
    status: EmploymentStatus
    department: str
    job_code: str
    hr_version: int
