"""HR actions against the hr_test database."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from hrsim.actions import HrActions
from hrsim.directory import FakeDirectoryFile
from hrsim.hr_database import HrDatabase

pytestmark = pytest.mark.integration


@pytest.fixture
def actions(tmp_path: Path) -> HrActions:
    connection_string = os.environ.get("TEST_HR_SQL_CONNECTION")
    if not connection_string:
        pytest.skip("TEST_HR_SQL_CONNECTION is not set; run scripts/test-integration.ps1")
    return HrActions(HrDatabase(connection_string), FakeDirectoryFile(tmp_path / "dir.json"))


def test_seed_hire_transfer_terminate_rehire(actions: HrActions) -> None:
    workers = actions.seed(12, seed=3)
    assert len(workers) == 12
    assert len(actions.directory.load()) == 12

    hired = actions.hire("ENG", "IC2", "Test", "Hire")
    assert hired.version == 1
    assert actions.directory.load()[hired.work_email].account_enabled

    moved = actions.transfer(hired.worker_id, "FIN", "MGR1")
    assert (moved.department, moved.job_code, moved.version) == ("FIN", "MGR1", 2)

    gone = actions.terminate(hired.worker_id)
    assert gone.employment_status == "terminated"
    assert gone.end_date is not None
    assert gone.version == 3
    assert not actions.directory.load()[hired.work_email].account_enabled

    back = actions.rehire(hired.worker_id, department="SUP")
    assert (back.employment_status, back.department, back.end_date, back.version) == (
        "active", "SUP", None, 4,
    )  # fmt: skip
    assert actions.directory.load()[hired.work_email].account_enabled


def test_rehire_of_an_employed_worker_is_refused(actions: HrActions) -> None:
    worker = actions.seed(6, seed=1)[0]
    with pytest.raises(ValueError, match="not terminated"):
        actions.rehire(worker.worker_id)


def test_unknown_worker_is_a_lookup_error(actions: HrActions) -> None:
    with pytest.raises(LookupError):
        actions.transfer("W999999", "ENG")
