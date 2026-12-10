"""Reconciliation: compares every system with HR and fixes or reports drift.

HR is the source of truth, so a run reads HR directly, not the hub's copy of
it, and compares each app's accounts (over SCIM) and the directory with it.
What happens to each finding follows the policy in ADR 0013:

* role_drift and leaver_active are fixed automatically, over SCIM, under the
  same per-person lock the provisioner uses, so a fix never interleaves with an
  event for the same person.
* orphan_account, missing_account and directory_mismatch are reported for a
  person to look at.

A problem keeps one finding row for as long as it lasts. Each run updates the
rows it sees again and closes open rows it no longer sees, but only for a scope
it read completely: if an app cannot be reached, its findings are left as they
were and the run is marked failed.

One run happens at a time; a run that starts while another is going simply
does not run.
"""

from __future__ import annotations

import json
import logging
import uuid
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from typing import Any

from core.model import WorkerRecord
from core.provisioning import Action, desired_account
from core.reconciliation import (
    Finding,
    FindingType,
    HrWorker,
    ObservedAccount,
    Remediation,
    compare_app,
    compare_directory,
)
from core.roles import RoleMappingRule, desired_roles
from core.validation import validate_fields
from lifecycle import hub_store
from lifecycle.db import LockTimeoutError, connect, held_lock
from lifecycle.directory import Directory
from lifecycle.hr_source import HrDatabaseReader
from lifecycle.hub_store import AppRow
from lifecycle.ingest import person_payload
from lifecycle.logs import CorrelatedLogger, correlated
from lifecycle.provisioner import apply_desired_state
from lifecycle.scim_client import ScimClient, ScimError

COMPONENT = "reconciler"
RUN_LOCK = "reconciliation"
_APP_FINDING_TYPES = (
    FindingType.ORPHAN_ACCOUNT.value,
    FindingType.LEAVER_ACTIVE.value,
    FindingType.ROLE_DRIFT.value,
    FindingType.MISSING_ACCOUNT.value,
)
_LOGGER = logging.getLogger("lifecycle.reconciler")


@dataclass
class ReconciliationResult:
    """What one reconciliation run found and did."""

    run_id: int | None
    status: str
    correlation_id: str
    counts: dict[str, int] = field(default_factory=dict)
    remediated: int = 0
    remediation_failures: int = 0
    closed: int = 0
    errors: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        """The result as JSON-friendly values."""
        return asdict(self)


# How long a fix waits for a person the provisioner is working on. Short, because
# the provisioner can hold the lock for a whole delivery while an app is down.
_PERSON_LOCK_TIMEOUT_MS = 10_000


class Reconciler:
    """Runs reconciliation across every active app and the directory."""

    def __init__(
        self,
        hub_sql_connection: str,
        hr_reader: HrDatabaseReader,
        directory: Directory | None,
        client_factory: Callable[[AppRow], ScimClient],
    ) -> None:
        """Reconcile using these sources.

        Args:
            hub_sql_connection: ODBC connection string for the hub database.
            hr_reader: Reads the HR database, the source of truth.
            directory: The directory, or None to skip directory checks.
            client_factory: Builds a SCIM client for an app.
        """
        self._hub = hub_sql_connection
        self._hr = hr_reader
        self._directory = directory
        self._client_factory = client_factory

    def run(self, trigger_source: str) -> ReconciliationResult:
        """Run reconciliation once.

        Args:
            trigger_source: ``timer`` or ``manual``, recorded on the run.

        Returns:
            The result. Its status is ``skipped`` if another run was in progress.
        """
        correlation_id = str(uuid.uuid4())
        log = correlated(_LOGGER, correlation_id)
        try:
            with held_lock(self._hub, RUN_LOCK, timeout_ms=1_000):
                return self._run(trigger_source, correlation_id, log)
        except LockTimeoutError:
            log.info("another reconciliation run is in progress; not starting a second one")
            return ReconciliationResult(None, "skipped", correlation_id)

    def _run(
        self, trigger_source: str, correlation_id: str, log: CorrelatedLogger
    ) -> ReconciliationResult:
        with connect(self._hub) as connection:
            run_id = hub_store.start_reconciliation_run(connection, trigger_source, correlation_id)
        result = ReconciliationResult(run_id, "running", correlation_id)
        counts = {t.value: 0 for t in FindingType}
        try:
            records = self._hr_records()
            workers = [_hr_worker(r) for r in records.values()]
            with connect(self._hub) as connection:
                rules = hub_store.load_rules(connection)
                apps = hub_store.load_active_apps(connection)
                person_ids = hub_store.person_ids_by_worker(connection)
            for app in apps:
                self._reconcile_app(app, workers, records, rules, person_ids, result, counts, log)
            if self._directory is not None:
                self._reconcile_directory(self._directory, workers, person_ids, result, counts, log)
        except Exception as error:
            log.exception("reconciliation run %s failed", run_id)
            result.errors.append(f"{type(error).__name__}: {error}")
        result.counts = counts
        result.status = "failed" if result.errors else "succeeded"
        with connect(self._hub) as connection:
            hub_store.finish_reconciliation_run(
                connection, run_id, result.status, counts, "; ".join(result.errors) or None
            )
            hub_store.add_audit(
                connection,
                component=COMPONENT,
                action="run_completed",
                correlation_id=correlation_id,
                details=result.as_dict(),
            )
        log.info(
            "reconciliation run %s %s: findings %s, remediated %d, closed %d",
            run_id, result.status, json.dumps(counts), result.remediated, result.closed,
        )  # fmt: skip
        return result

    def _hr_records(self) -> dict[str, WorkerRecord]:
        """Every valid HR worker. Invalid rows are ingest's to quarantine, not reconciled."""
        reference = self._hr.reference_data()
        records: dict[str, WorkerRecord] = {}
        for fields in self._hr.worker_rows():
            record = validate_fields(fields, reference)
            if isinstance(record, WorkerRecord):
                records[record.worker_id] = record
        return records

    def _reconcile_app(
        self,
        app: AppRow,
        workers: list[HrWorker],
        records: dict[str, WorkerRecord],
        rules: list[RoleMappingRule],
        person_ids: dict[str, int],
        result: ReconciliationResult,
        counts: dict[str, int],
        log: CorrelatedLogger,
    ) -> None:
        try:
            with self._client_factory(app) as client:
                users = client.list_users(result.correlation_id)
        except ScimError as error:
            # Without a complete list, nothing can be concluded about this app.
            result.errors.append(f"{app.name}: could not list accounts: {error}")
            log.error("%s: could not list accounts; its findings are left as they were", app.name)
            return

        accounts = [
            ObservedAccount(u.id, u.user_name, u.external_id, u.active, u.roles) for u in users
        ]
        findings = compare_app(
            workers, accounts, lambda dept, job: desired_roles(rules, app.app_id, dept, job)
        )
        with connect(self._hub) as connection:
            for user in users:
                worker_id = (user.external_id or "").upper()
                hub_store.upsert_app_account(
                    connection,
                    app_id=app.app_id,
                    account_id=user.id,
                    user_name=user.user_name,
                    person_id=person_ids.get(worker_id),
                    is_active=user.active,
                    roles=user.roles,
                )
        for finding in findings:
            counts[finding.finding_type.value] += 1
            person_id = person_ids.get(finding.worker_id) if finding.worker_id else None
            with connect(self._hub) as connection:
                recorded = hub_store.record_finding(
                    connection,
                    run_id=result.run_id or 0,
                    finding_type=finding.finding_type.value,
                    subject_key=finding.subject_key,
                    app_id=app.app_id,
                    person_id=person_id,
                    details=dict(finding.details),
                )
                if recorded.is_new:
                    _audit_finding(connection, result.correlation_id, app, person_id, finding)
            if recorded.resolution == "open" and finding.remediation is Remediation.AUTO_REMEDIATE:
                self._remediate(
                    app, finding, recorded.finding_id, records, rules, person_id, result, log
                )
        with connect(self._hub) as connection:
            result.closed += hub_store.close_findings_not_seen(
                connection, result.run_id or 0, app.app_id, _APP_FINDING_TYPES
            )

    def _remediate(
        self,
        app: AppRow,
        finding: Finding,
        finding_id: int,
        records: dict[str, WorkerRecord],
        rules: list[RoleMappingRule],
        person_id: int | None,
        result: ReconciliationResult,
        log: CorrelatedLogger,
    ) -> None:
        record = records.get(finding.worker_id or "")
        if record is None or person_id is None:
            # The hub has not ingested this worker yet, so there is no person to
            # lock; the next ingest provisions them and a later run re-checks.
            log.info(
                "%s: %s for %s left open until the worker is ingested",
                app.name,
                finding.finding_type,
                finding.worker_id,
            )
            return
        roles = desired_roles(rules, app.app_id, record.department, record.job_code)
        desired = desired_account(record.employment_status, roles)
        detail: dict[str, Any] = {
            "finding_id": finding_id,
            "finding_type": finding.finding_type.value,
        }
        try:
            with (
                held_lock(self._hub, f"person:{person_id}", _PERSON_LOCK_TIMEOUT_MS),
                self._client_factory(app) as client,
            ):
                applied = apply_desired_state(
                    client, person_payload(record), desired, result.correlation_id
                )
        except (ScimError, LockTimeoutError) as error:
            # A busy person (the provisioner holds their lock while it retries an
            # app that is down) must not stop the rest of the run: this finding
            # stays open and the next run tries again.
            result.remediation_failures += 1
            with connect(self._hub) as connection:
                hub_store.insert_remediation_operation(
                    connection, app_id=app.app_id, person_id=person_id, action=None,
                    status="failed", correlation_id=result.correlation_id, detail=detail,
                    hr_version=None, last_error=str(error),
                )  # fmt: skip
            log.error(
                "%s: could not fix %s for %s: %s",
                app.name,
                finding.finding_type,
                record.worker_id,
                error,
            )
            return

        detail |= {"granted": list(applied.granted), "revoked": list(applied.revoked)}
        with connect(self._hub) as connection:
            hub_store.insert_remediation_operation(
                connection, app_id=app.app_id, person_id=person_id, action=applied.action.value,
                status="succeeded", correlation_id=result.correlation_id, detail=detail,
                hr_version=record.version,
            )  # fmt: skip
            note = (
                f"fixed by reconciliation: {applied.action.value}"
                if applied.action is not Action.NO_CHANGE
                else "already correct when reconciliation went to fix it"
            )
            hub_store.resolve_finding(connection, finding_id, "auto_remediated", note)
            hub_store.add_audit(
                connection,
                component=COMPONENT,
                action="auto_remediated",
                correlation_id=result.correlation_id,
                person_id=person_id,
                app_id=app.app_id,
                details=detail | {"action": applied.action.value},
            )
            if applied.user is not None:
                hub_store.upsert_app_account(
                    connection, app_id=app.app_id, account_id=applied.user.id,
                    user_name=applied.user.user_name, person_id=person_id,
                    is_active=applied.user.active, roles=applied.user.roles,
                )  # fmt: skip
        result.remediated += 1
        log.info(
            "%s: fixed %s for %s (%s)",
            app.name,
            finding.finding_type,
            record.worker_id,
            applied.action.value,
        )

    def _reconcile_directory(
        self,
        directory: Directory,
        workers: list[HrWorker],
        person_ids: dict[str, int],
        result: ReconciliationResult,
        counts: dict[str, int],
        log: CorrelatedLogger,
    ) -> None:
        try:
            accounts = directory.list_accounts()
        except (OSError, ValueError, KeyError) as error:
            result.errors.append(f"directory: could not read accounts: {error}")
            log.error("could not read the directory; its findings are left as they were")
            return
        for finding in compare_directory(workers, accounts):
            counts[finding.finding_type.value] += 1
            person_id = person_ids.get(finding.worker_id) if finding.worker_id else None
            with connect(self._hub) as connection:
                recorded = hub_store.record_finding(
                    connection,
                    run_id=result.run_id or 0,
                    finding_type=finding.finding_type.value,
                    subject_key=finding.subject_key,
                    app_id=None,
                    person_id=person_id,
                    details=dict(finding.details),
                )
                if recorded.is_new:
                    _audit_finding(connection, result.correlation_id, None, person_id, finding)
        with connect(self._hub) as connection:
            result.closed += hub_store.close_findings_not_seen(
                connection, result.run_id or 0, None, (FindingType.DIRECTORY_MISMATCH.value,)
            )


def _hr_worker(record: WorkerRecord) -> HrWorker:
    return HrWorker(
        worker_id=record.worker_id,
        work_email=record.work_email,
        status=record.employment_status,
        department=record.department,
        job_code=record.job_code,
    )


def _audit_finding(
    connection: Any,
    correlation_id: str,
    app: AppRow | None,
    person_id: int | None,
    finding: Finding,
) -> None:
    hub_store.add_audit(
        connection,
        component=COMPONENT,
        action="finding_opened",
        correlation_id=correlation_id,
        person_id=person_id,
        app_id=app.app_id if app else None,
        details={
            "finding_type": finding.finding_type.value,
            "subject_key": finding.subject_key,
            "remediation": finding.remediation.value,
            **dict(finding.details),
        },
    )
