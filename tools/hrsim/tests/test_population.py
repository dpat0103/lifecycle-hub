"""Synthetic HR population: deterministic, realistic and synthetic only."""

from __future__ import annotations

from datetime import date

import pytest

from hrsim.population import EMAIL_DOMAIN, generate_population, unique_email

DEPARTMENTS = ["ENG", "FIN", "SUP"]
TODAY = date(2026, 12, 9)


def test_same_seed_gives_the_same_population() -> None:
    assert generate_population(30, 7, DEPARTMENTS, TODAY) == generate_population(
        30, 7, DEPARTMENTS, TODAY
    )


def test_different_seed_gives_a_different_population() -> None:
    assert generate_population(30, 7, DEPARTMENTS, TODAY) != generate_population(
        30, 8, DEPARTMENTS, TODAY
    )


def test_population_has_the_requested_size_and_unique_ids_and_emails() -> None:
    workers = generate_population(50, 1, DEPARTMENTS, TODAY)
    assert len(workers) == 50
    assert len({w.worker_id for w in workers}) == 50
    assert len({w.work_email for w in workers}) == 50
    assert all(w.work_email.endswith(f"@{EMAIL_DOMAIN}") for w in workers)


def test_managers_come_before_their_reports_and_share_the_department() -> None:
    workers = generate_population(60, 3, DEPARTMENTS, TODAY)
    position = {w.worker_id: i for i, w in enumerate(workers)}
    by_id = {w.worker_id: w for w in workers}
    for worker in workers:
        if worker.manager_worker_id is None:
            assert worker.job_code == "DIR1"
            continue
        manager = by_id[worker.manager_worker_id]
        assert position[manager.worker_id] < position[worker.worker_id]
        assert manager.department == worker.department
        assert manager.employment_status == "active"


def test_terminated_workers_have_an_end_date_after_they_started() -> None:
    workers = generate_population(200, 5, DEPARTMENTS, TODAY)
    terminated = [w for w in workers if w.employment_status == "terminated"]
    assert terminated
    assert all(w.end_date is not None and w.end_date >= w.start_date for w in terminated)
    assert all(w.end_date is None for w in workers if w.employment_status != "terminated")


def test_unique_email_adds_a_number_on_collision() -> None:
    taken: set[str] = set()
    assert unique_email("Avery", "Stone", taken) == "avery.stone@example.test"
    assert unique_email("Avery", "Stone", taken) == "avery.stone2@example.test"


@pytest.mark.parametrize(("count", "departments"), [(0, DEPARTMENTS), (5, [])])
def test_invalid_arguments_are_rejected(count: int, departments: list[str]) -> None:
    with pytest.raises(ValueError):
        generate_population(count, 1, departments, TODAY)
