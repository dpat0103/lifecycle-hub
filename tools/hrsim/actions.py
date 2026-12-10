"""HR actions: the changes HR makes, plus IT's matching directory upkeep.

Each action changes the HR database the way the HR system would and keeps the
fake directory roughly in step, the way an IT process would. The scenario
commands, the CLI and the simulator's web page all go through these functions.
"""

from __future__ import annotations

import os
import random
import uuid
from datetime import UTC, date, datetime

from azure.storage.blob import BlobServiceClient

from hrsim.directory import FakeDirectoryFile
from hrsim.hr_database import HrDatabase, Worker
from hrsim.nightly_file import build_nightly_file
from hrsim.population import (
    FIRST_NAMES,
    LAST_NAMES,
    SyntheticWorker,
    generate_population,
    unique_email,
    worker_id_for,
)


class HrActions:
    """The simulated HR system's operations."""

    def __init__(self, database: HrDatabase, directory: FakeDirectoryFile) -> None:
        """Act on this HR database and directory file."""
        self.database = database
        self.directory = directory

    @classmethod
    def from_environment(cls) -> HrActions:
        """Actions against the databases and files named in the environment."""
        return cls(HrDatabase.from_environment(), FakeDirectoryFile.from_environment())

    def seed(self, count: int, seed: int) -> list[Worker]:
        """Replace the whole HR population with a deterministic synthetic one.

        The directory is rebuilt to match: an enabled account for everyone still
        employed and a disabled one for anyone already terminated.
        """
        departments, _ = self.database.reference_data()
        population = generate_population(count, seed, departments, date.today())
        self.database.replace_population(population)
        self.directory.save({})
        for w in population:
            self.directory.upsert(
                w.worker_id,
                w.work_email,
                f"{w.first_name} {w.last_name}",
                enabled=w.employment_status != "terminated",
            )
        return self.database.list_workers()

    def hire(
        self,
        department: str,
        job_code: str,
        first_name: str | None = None,
        last_name: str | None = None,
        manager_worker_id: str | None = None,
        create_directory_account: bool = True,
    ) -> Worker:
        """Hire a new worker starting today; names are random if not given."""
        rng = random.Random()
        first = first_name or rng.choice(FIRST_NAMES)
        last = last_name or rng.choice(LAST_NAMES)
        worker = SyntheticWorker(
            worker_id=worker_id_for(self.database.next_worker_number()),
            first_name=first,
            last_name=last,
            work_email=unique_email(first, last, self.database.emails_in_use()),
            department=department,
            job_code=job_code,
            manager_worker_id=manager_worker_id,
            employment_status="active",
            start_date=date.today(),
            end_date=None,
        )
        self.database.insert_worker(worker)
        if create_directory_account:
            self.directory.upsert(
                worker.worker_id, worker.work_email, f"{first} {last}", enabled=True
            )
        hired = self.database.get_worker(worker.worker_id)
        if hired is None:
            raise LookupError(f"worker {worker.worker_id} was not saved")
        return hired

    def transfer(self, worker_id: str, department: str, job_code: str | None = None) -> Worker:
        """Move a worker to another department and, optionally, another job."""
        changes: dict[str, object] = {"department": department}
        if job_code:
            changes["job_code"] = job_code
        return self.database.update_worker(worker_id, **changes)

    def terminate(self, worker_id: str, end_date: date | None = None) -> Worker:
        """Terminate a worker. IT disables their directory account."""
        worker = self._require(worker_id)
        last_day = max(end_date or date.today(), worker.start_date)
        updated = self.database.update_worker(
            worker_id, employment_status="terminated", end_date=last_day
        )
        self.directory.set_enabled(updated.work_email, False)
        return updated

    def rehire(
        self, worker_id: str, department: str | None = None, job_code: str | None = None
    ) -> Worker:
        """Bring a terminated worker back from today. IT re-enables their account."""
        worker = self._require(worker_id)
        if worker.employment_status != "terminated":
            raise ValueError(f"worker {worker_id} is not terminated")
        changes: dict[str, object] = {
            "employment_status": "active",
            "start_date": date.today(),
            "end_date": None,
        }
        if department:
            changes["department"] = department
        if job_code:
            changes["job_code"] = job_code
        updated = self.database.update_worker(worker_id, **changes)
        display = f"{updated.first_name} {updated.last_name}"
        self.directory.upsert(updated.worker_id, updated.work_email, display, enabled=True)
        return updated

    def set_leave(self, worker_id: str, on_leave: bool) -> Worker:
        """Start or end a leave of absence (no change to access, ADR 0008)."""
        worker = self._require(worker_id)
        if worker.employment_status == "terminated":
            raise ValueError(f"worker {worker_id} is terminated")
        status = "leave" if on_leave else "active"
        return self.database.update_worker(worker_id, employment_status=status)

    def drop_nightly_file(self, bad_rows: list[str]) -> tuple[str, str]:
        """Export every worker as the nightly file and upload it to the HR drop container.

        Returns:
            The blob name and the file text.
        """
        rows = [w.as_file_row() for w in self.database.list_workers()]
        text = build_nightly_file(rows, bad_rows)
        stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
        name = f"hr-workers-{stamp}-{uuid.uuid4().hex[:6]}.csv"
        service = BlobServiceClient.from_connection_string(os.environ["STORAGE_CONNECTION"])
        container = service.get_container_client(os.environ["HR_DROP_CONTAINER"])
        if not container.exists():
            container.create_container()
        container.upload_blob(name, text.encode("utf-8"))
        return name, text

    def _require(self, worker_id: str) -> Worker:
        worker = self.database.get_worker(worker_id)
        if worker is None:
            raise LookupError(f"worker {worker_id} does not exist")
        return worker
