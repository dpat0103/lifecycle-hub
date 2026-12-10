"""Reconciliation runs against the hr_test and hub_test databases.

Each test first brings HR and the fake app in line (ingest, then provision),
then introduces one kind of drift and checks what a run does with it.
"""

from __future__ import annotations

import json

import pytest

from hrsim.actions import HrActions
from lifecycle import hub_store, reconciler
from lifecycle.db import held_lock
from tests.integration.conftest import Harness

pytestmark = pytest.mark.integration


def _in_sync(harness: Harness) -> None:
    harness.ingest.run_database()
    harness.deliver_all()


def _employed(hr: HrActions) -> list[str]:
    return [w.worker_id for w in hr.database.list_workers() if w.employment_status == "active"]


def _finding(harness: Harness, finding_type: str) -> tuple[object, ...]:
    connection = harness.connect()
    try:
        row = connection.execute(
            "SELECT finding_id, resolution, subject_key, last_seen_run_id, details "
            "FROM dbo.reconciliation_finding WHERE finding_type = ? AND app_id IS NOT NULL",
            finding_type,
        ).fetchone()
    finally:
        connection.close()
    assert row is not None, f"no {finding_type} finding"
    return tuple(row)


def test_a_system_in_sync_has_no_app_findings(harness: Harness) -> None:
    _in_sync(harness)
    result = harness.reconciler.run("manual")
    assert result.status == "succeeded", result.errors
    app_counts = {k: v for k, v in result.counts.items() if k != "directory_mismatch"}
    assert set(app_counts.values()) == {0}
    assert result.counts["directory_mismatch"] == 0


def test_role_drift_is_fixed_automatically(harness: Harness, hr: HrActions) -> None:
    _in_sync(harness)
    worker_id = _employed(hr)[0]
    user = harness.app.by_external_id(worker_id)
    assert user is not None
    user.roles.add("tickets.admin")

    result = harness.reconciler.run("manual")
    assert result.counts["role_drift"] == 1
    assert result.remediated == 1
    assert "tickets.admin" not in user.roles
    _, resolution, subject, _, details = _finding(harness, "role_drift")
    assert (resolution, subject) == ("auto_remediated", worker_id)
    assert json.loads(str(details))["unexpected_roles"] == ["tickets.admin"]
    assert (
        harness.scalar(
            "SELECT COUNT(*) FROM dbo.provisioning_operation WHERE origin = 'reconciliation' "
            "AND status = 'succeeded' AND action = 'update_roles' AND hr_version IS NOT NULL"
        )
        == 1
    )


def test_active_leaver_is_deactivated(harness: Harness, hr: HrActions) -> None:
    _in_sync(harness)
    worker_id = _employed(hr)[0]
    hr.terminate(worker_id)  # HR changed, but the hub has not ingested it yet

    result = harness.reconciler.run("manual")
    assert result.counts["leaver_active"] == 1
    user = harness.app.by_external_id(worker_id)
    assert user is not None and not user.active


def test_late_event_after_a_reconciliation_fix_is_stale(harness: Harness, hr: HrActions) -> None:
    _in_sync(harness)
    worker_id = _employed(hr)[0]
    hr.transfer(worker_id, "SUP", "IC1")
    harness.ingest.run_database()
    [mover] = harness.take_messages()
    hr.terminate(worker_id)
    harness.reconciler.run("manual")  # fixes the account to HR's latest: inactive

    harness.provisioner.handle(mover, 1)  # the older mover arrives late
    user = harness.app.by_external_id(worker_id)
    assert user is not None and not user.active
    assert (
        harness.scalar(
            "SELECT o.status FROM dbo.provisioning_operation o "
            "JOIN dbo.lifecycle_event e ON e.event_id = o.event_id WHERE e.idempotency_key = ?",
            mover.idempotency_key,
        )
        == "skipped"
    )


def test_orphan_is_reported_once_and_closed_when_it_goes(harness: Harness) -> None:
    _in_sync(harness)
    orphan = harness.app.add_user("someone.else@example.test", "W999999", ["app.user"])

    first = harness.reconciler.run("manual")
    finding_id, resolution, subject, _, _ = _finding(harness, "orphan_account")
    assert (resolution, subject) == ("open", f"account:{orphan.id}")
    assert orphan.active  # reported, never changed

    second = harness.reconciler.run("manual")
    again = _finding(harness, "orphan_account")
    assert again[0] == finding_id
    assert again[3] == second.run_id != first.run_id
    assert harness.scalar("SELECT COUNT(*) FROM dbo.reconciliation_finding") == 1

    del harness.app.users[orphan.id]
    third = harness.reconciler.run("manual")
    assert third.closed == 1
    assert _finding(harness, "orphan_account")[1] == "manually_resolved"


def test_missing_account_is_reported(harness: Harness, hr: HrActions) -> None:
    _in_sync(harness)
    user = harness.app.by_external_id(_employed(hr)[0])
    assert user is not None
    del harness.app.users[user.id]
    writes = len(harness.app.writes())
    result = harness.reconciler.run("manual")
    assert result.counts["missing_account"] == 1
    assert _finding(harness, "missing_account")[1] == "open"
    assert len(harness.app.writes()) == writes  # reported, not created


def test_an_unreachable_app_fails_the_run_and_closes_nothing(harness: Harness) -> None:
    _in_sync(harness)
    harness.app.add_user("someone.else@example.test", "W999999")
    harness.reconciler.run("manual")
    harness.app.down = True
    result = harness.reconciler.run("manual")
    assert result.status == "failed"
    assert result.closed == 0
    assert _finding(harness, "orphan_account")[1] == "open"
    assert (
        harness.scalar("SELECT TOP 1 status FROM dbo.reconciliation_run ORDER BY run_id DESC")
        == "failed"
    )


def test_an_accepted_finding_stays_accepted(harness: Harness) -> None:
    _in_sync(harness)
    harness.app.add_user("service.account@example.test", None)
    harness.reconciler.run("manual")
    finding_id = _finding(harness, "orphan_account")[0]
    harness.execute(
        "UPDATE dbo.reconciliation_finding SET resolution = 'accepted' WHERE finding_id = ?",
        finding_id,
    )
    harness.reconciler.run("manual")
    assert harness.scalar("SELECT COUNT(*) FROM dbo.reconciliation_finding") == 1
    assert _finding(harness, "orphan_account")[1] == "accepted"


def test_directory_mismatch_is_reported(harness: Harness, hr: HrActions) -> None:
    _in_sync(harness)
    worker = hr.database.get_worker(_employed(hr)[0])
    assert worker is not None
    assert hr.directory.remove(worker.work_email)
    result = harness.reconciler.run("manual")
    assert result.counts["directory_mismatch"] == 1


def test_a_busy_person_does_not_stop_the_run(
    harness: Harness, hr: HrActions, monkeypatch: pytest.MonkeyPatch
) -> None:
    _in_sync(harness)
    busy, other = _employed(hr)[:2]
    for worker_id in (busy, other):
        user = harness.app.by_external_id(worker_id)
        assert user is not None
        user.roles.add("tickets.admin")
    busy_person = harness.scalar("SELECT person_id FROM dbo.person WHERE hr_worker_id = ?", busy)
    monkeypatch.setattr(reconciler, "_PERSON_LOCK_TIMEOUT_MS", 200)

    # The provisioner holds a person's lock while it retries an app that is down.
    with held_lock(harness.hub_cs, f"person:{busy_person}"):
        result = harness.reconciler.run("manual")

    assert result.status == "succeeded"
    assert result.counts["role_drift"] == 2
    assert (result.remediated, result.remediation_failures) == (1, 1)
    busy_user, other_user = harness.app.by_external_id(busy), harness.app.by_external_id(other)
    assert busy_user is not None and other_user is not None
    assert "tickets.admin" in busy_user.roles
    assert "tickets.admin" not in other_user.roles
    assert (
        harness.scalar(
            "SELECT resolution FROM dbo.reconciliation_finding f JOIN dbo.person p "
            "ON p.person_id = f.person_id WHERE p.hr_worker_id = ?",
            busy,
        )
        == "open"
    )


def test_operators_close_only_open_findings(harness: Harness, hr: HrActions) -> None:
    _in_sync(harness)
    harness.app.add_user("someone.else@example.test", external_id=None)
    harness.reconciler.run("manual")
    finding_id = _finding(harness, "orphan_account")[0]
    connection = harness.connect()
    try:
        assert hub_store.resolve_finding(connection, int(str(finding_id)), "accepted", "known")
        assert not hub_store.resolve_finding(
            connection, int(str(finding_id)), "manually_resolved", None
        )
    finally:
        connection.close()
    assert (
        harness.scalar(
            "SELECT resolution_note FROM dbo.reconciliation_finding WHERE finding_id = ?",
            finding_id,
        )
        == "known"
    )
