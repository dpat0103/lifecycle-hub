"""Deterministic synthetic HR population.

The same seed always produces the same workers, so a demo or a test can be
repeated exactly. Names are drawn from short invented lists and every email is
on the reserved ``example.test`` domain.
"""

from __future__ import annotations

import random
from dataclasses import dataclass
from datetime import date, timedelta

EMAIL_DOMAIN = "example.test"

FIRST_NAMES = (
    "Avery", "Blake", "Casey", "Dana", "Elliot", "Finley", "Gray", "Harper", "Indigo", "Jules",
    "Kai", "Logan", "Morgan", "Noel", "Oakley", "Parker", "Quinn", "Reese", "Sage", "Tatum",
    "Umber", "Vale", "Wren", "Xen", "Yael", "Zion", "Arden", "Bowie", "Cove", "Dell",
)  # fmt: skip
LAST_NAMES = (
    "Ashford", "Brightwater", "Calder", "Dunmore", "Ellwood", "Fairbank", "Glenholm", "Hartwell",
    "Ivers", "Jarrow", "Kestrel", "Larkmoor", "Merrow", "Northcote", "Oakhurst", "Pellow",
    "Quarry", "Redfern", "Stonebridge", "Thornby", "Underhill", "Vantry", "Whitlow", "Yarrow",
)  # fmt: skip

INDIVIDUAL_JOBS = ("IC1", "IC2", "IC3")


@dataclass(frozen=True)
class SyntheticWorker:
    """One generated worker, ready to insert into ``hr.worker``."""

    worker_id: str
    first_name: str
    last_name: str
    work_email: str
    department: str
    job_code: str
    manager_worker_id: str | None
    employment_status: str
    start_date: date
    end_date: date | None


def worker_id_for(number: int) -> str:
    """The HR key for the n-th worker, for example ``W000042``."""
    return f"W{number:06d}"


def unique_email(first_name: str, last_name: str, taken: set[str]) -> str:
    """A work email for this name that is not in ``taken``; adds it to ``taken``."""
    base = f"{first_name}.{last_name}".lower()
    candidate = f"{base}@{EMAIL_DOMAIN}"
    suffix = 2
    while candidate in taken:
        candidate = f"{base}{suffix}@{EMAIL_DOMAIN}"
        suffix += 1
    taken.add(candidate)
    return candidate


def generate_population(
    count: int, seed: int, departments: list[str], today: date
) -> list[SyntheticWorker]:
    """Generate ``count`` workers spread across ``departments``.

    Each department gets a director, then managers, then individual contributors
    who report to a manager in their department. About one worker in twenty is
    already terminated and one in thirty is on leave, so a fresh population
    exercises those paths too. Workers are returned managers first, so they can
    be inserted in order without breaking the manager foreign key.

    Args:
        count: Number of workers to generate.
        seed: Random seed; the same seed gives the same population.
        departments: Department codes to use.
        today: The date the population is generated on.

    Returns:
        The workers, directors and managers before the people who report to them.
    """
    if count < 1:
        raise ValueError("count must be at least 1")
    if not departments:
        raise ValueError("at least one department is needed")
    rng = random.Random(seed)
    taken_emails: set[str] = set()
    by_department: dict[str, list[SyntheticWorker]] = {d: [] for d in departments}
    workers: list[SyntheticWorker] = []

    for number in range(1, count + 1):
        department = departments[(number - 1) % len(departments)]
        colleagues = by_department[department]
        directors = [w for w in colleagues if w.job_code == "DIR1"]
        managers = [w for w in colleagues if w.job_code == "MGR1"]
        if not directors:
            job_code, manager = "DIR1", None
        elif len(managers) < 1 + len(colleagues) // 6:
            job_code, manager = "MGR1", directors[0].worker_id
        else:
            job_code = rng.choice(INDIVIDUAL_JOBS)
            manager = rng.choice(managers).worker_id

        first, last = rng.choice(FIRST_NAMES), rng.choice(LAST_NAMES)
        start = today - timedelta(days=rng.randint(30, 2500))
        status, end = "active", None
        roll = rng.random()
        # Directors and managers stay active so everyone keeps a valid manager.
        if job_code in INDIVIDUAL_JOBS and roll < 0.05:
            status, end = "terminated", today - timedelta(days=rng.randint(1, 25))
        elif job_code in INDIVIDUAL_JOBS and roll < 0.08:
            status = "leave"

        worker = SyntheticWorker(
            worker_id=worker_id_for(number),
            first_name=first,
            last_name=last,
            work_email=unique_email(first, last, taken_emails),
            department=department,
            job_code=job_code,
            manager_worker_id=manager,
            employment_status=status,
            start_date=start,
            end_date=end,
        )
        colleagues.append(worker)
        workers.append(worker)

    rank = {"DIR1": 0, "MGR1": 1}
    return sorted(workers, key=lambda w: (rank.get(w.job_code, 2), w.worker_id))
