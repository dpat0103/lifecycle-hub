"""Demo scenarios 1 to 9 from AGENTS.md Section 12, as runnable checks.

Each scenario makes one change the way a person would (in HR, or directly in
the app), then waits for the system to react and checks the outcome. They
assume a freshly seeded population (``pwsh scripts/dev-reset.ps1 -Seed 40``)
but tolerate earlier runs: each picks workers no other scenario has touched.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable
from typing import Any

from scenarios.system import ScenarioError, System, check, require, utc_now

Scenario = Callable[[System], str]


def _person(system: System, worker_id: str) -> dict[str, Any]:
    return require(system.person(worker_id), f"the hub does not know {worker_id}")


def joiner(system: System) -> str:
    """1. A new HR worker gets an app account with the mapped roles."""
    hired = system.hr("POST", "/api/hire", {"department": "SAL", "job": "IC2"})
    worker_id = hired["worker_id"]
    system.used.add(worker_id)
    system.log(f"    hired {worker_id} into SAL / IC2")
    system.ingest_now()
    system.wait_for_event_outcome(worker_id, "joiner")
    account = require(system.account(_person(system, worker_id)), f"{worker_id} has no app account")
    check(account["is_active"], f"{worker_id}'s app account is not active")
    expected = system.expected_roles("SAL", "IC2")
    check(
        sorted(account["roles"]) == expected, f"roles are {account['roles']}, expected {expected}"
    )
    # Check the app itself too, not only what the hub recorded.
    user = system.app_user(_person(system, worker_id)["user_principal_name"])
    check(user["active"] and sorted(user["roles"]) == expected, f"the app holds {user}")
    check(user["externalId"] == worker_id, f"the app account is not linked to {worker_id}")
    return f"{worker_id} has an active account with {', '.join(expected)}"


def mover(system: System) -> str:
    """2. A department change removes old roles and grants new ones."""
    # Someone the move takes a role from, so removal is really tested.
    worker = system.pick_worker(lambda p: system.loses_a_role(p, "FIN", "IC2"))
    worker_id = worker["hr_worker_id"]
    before = system.expected_roles(worker["department"], worker["job_code"])
    after = system.expected_roles("FIN", "IC2")
    system.log(
        f"    moving {worker_id} from {worker['department']}/{worker['job_code']} to FIN/IC2"
    )
    system.hr("POST", f"/api/workers/{worker_id}/transfer", {"department": "FIN", "job": "IC2"})
    system.ingest_now()
    system.wait_for_event_outcome(worker_id, "mover")
    account = require(system.account(_person(system, worker_id)), f"{worker_id} has no app account")
    check(sorted(account["roles"]) == after, f"roles are {account['roles']}, expected {after}")
    user = system.app_user(worker["user_principal_name"])
    check(sorted(user["roles"]) == after, f"the app holds {user['roles']}, expected {after}")
    removed = sorted(set(before) - set(after))
    granted = sorted(set(after) - set(before))
    return f"{worker_id}: granted {granted or 'nothing'}, removed {removed or 'nothing'}"


def leaver(system: System) -> str:
    """3. A termination deactivates the account, with timestamps in the audit trail."""
    worker = system.pick_worker()
    worker_id = worker["hr_worker_id"]
    system.log(f"    terminating {worker_id}")
    system.hr("POST", f"/api/workers/{worker_id}/terminate", {})
    system.ingest_now()
    event = system.wait_for_event_outcome(worker_id, "leaver")
    person = _person(system, worker_id)
    account = require(system.account(person), f"{worker_id} has no app account")
    check(not account["is_active"], f"{worker_id}'s account is still active")
    provisioned = [
        a
        for a in person["audit"]
        if a["action"] == "provisioned" and a["event_id"] == event["event_id"]
    ]
    check(provisioned, f"no audit entry records {worker_id}'s deactivation")
    check(
        not system.app_user(worker["user_principal_name"])["active"], "the app still has it active"
    )
    return (
        f"{worker_id} deactivated (roles kept per ADR 0012); "
        f"detected {event['detected_at']}, applied {provisioned[0]['occurred_at']}"
    )


def app_down(system: System) -> str:
    """4. The app is down during a leaver event; the hub retries and succeeds once it is back."""
    worker = system.pick_worker()
    worker_id = worker["hr_worker_id"]
    system.run_script("stop-app.ps1")
    try:
        system.wait_for("the app to stop answering", system.app_is_down, timeout=20, every=1)
        system.hr("POST", f"/api/workers/{worker_id}/terminate", {})
        system.log(f"    terminated {worker_id} while the app is down")
        system.ingest_now()

        def retrying() -> bool:
            found = system.event_operations(worker_id, "leaver")
            return bool(
                found
                and found[1]
                and found[1][0]["attempt_count"] >= 1
                and found[1][0]["last_error"]
            )

        system.wait_for("the hub to fail its first attempt and retry", retrying, timeout=60)
    finally:
        system.run_script("start-app.ps1", "-Background")
    # The hub keeps retrying for a few minutes before it dead-letters (docs/runbook.md).
    system.wait_for_event_outcome(worker_id, "leaver", timeout=180)
    _, operations = require(
        system.event_operations(worker_id, "leaver"), "the leaver event is gone"
    )
    check(
        len(operations) == 1, f"expected one operation for the leaver event, got {len(operations)}"
    )
    operation = operations[0]
    account = require(system.account(_person(system, worker_id)), f"{worker_id} has no app account")
    check(not account["is_active"], f"{worker_id}'s account is still active")
    return f"{worker_id} deactivated after {operation['attempt_count']} attempts, one operation"


def duplicate_delivery(system: System) -> str:
    """5. The same event delivered twice produces one effect."""
    worker = system.pick_worker()
    worker_id = worker["hr_worker_id"]
    event, operations = require(
        system.event_operations(worker_id, "joiner"), f"{worker_id} has no joiner event"
    )
    user = system.app_user(worker["user_principal_name"])
    # Only an audit entry newer than this counts, so an earlier run's cannot pass the check.
    since = max((a["audit_id"] for a in _person(system, worker_id)["audit"]), default=0)
    system.log(f"    sending {event['idempotency_key']} again")
    system.hub("POST", f"/api/events/{event['event_id']}/redeliver")

    def skipped() -> bool:
        person = system.person(worker_id) or {"audit": []}
        return any(
            a["action"] == "duplicate_skipped"
            and a["event_id"] == event["event_id"]
            and a["audit_id"] > since
            for a in person["audit"]
        )

    system.wait_for("the provisioner to recognize the duplicate", skipped)
    again = system.event_operations(worker_id, "joiner")
    check(
        again is not None and len(again[1]) == len(operations),
        "the duplicate created another operation",
    )
    after = system.app_user(worker["user_principal_name"])
    check(
        after["updatedAt"] == user["updatedAt"], "the app account changed on the duplicate delivery"
    )
    return f"{event['idempotency_key']} delivered twice: one operation, the app untouched"


def bad_hr_row(system: System) -> str:
    """6. Invalid rows in the nightly file are quarantined; the rest is processed."""
    kinds = ["missing_field", "invalid_date", "unknown_department", "duplicate_worker_id"]
    dropped = system.hr("POST", "/api/drop-file", {"bad_rows": kinds})
    blob = dropped["blob"]
    system.log(f"    dropped {blob} with {len(kinds)} bad rows")

    def batch() -> dict[str, object] | None:
        for b in system.hub("GET", "/api/console/batches?limit=20"):
            if b["source_name"] == blob and b["status"] != "running":
                return dict(b)
        return None

    found = system.wait_for("the hub to pick up the file", batch, timeout=120, every=3)
    check(found["status"] == "succeeded", f"the file batch {found['status']}: {found.get('error')}")
    rejections = [
        r
        for r in system.hub("GET", "/api/console/rejections?limit=100")
        if r["source_name"] == blob
    ]
    check(
        len(rejections) >= len(kinds),
        f"expected at least {len(kinds)} quarantined rows, got {len(rejections)}",
    )
    rows_read, rejected = int(str(found["rows_read"])), int(str(found["rows_rejected"]))
    check(rows_read > rejected, "every row was rejected; the good rows were not processed")
    reasons = "; ".join(sorted({str(r["reason"])[:50] for r in rejections}))
    return f"{rejected} of {rows_read} rows quarantined ({reasons}); the rest processed"


def drift(system: System) -> str:
    """7. A role granted directly in the app is caught by reconciliation and removed."""
    worker = system.pick_worker()
    worker_id = worker["hr_worker_id"]
    user = system.app_user(worker["user_principal_name"])
    role = next(r for r in ("tickets.admin", "scenario.extra") if r not in user["roles"])
    system.admin("POST", f"/users/{user['id']}/roles", {"role": role})
    system.log(f"    granted {role} to {worker_id} directly in the app")
    result = system.reconcile()
    findings = system.hub("GET", "/api/console/findings?resolution=auto_remediated&limit=100")
    finding = next(
        (
            f
            for f in findings
            if f["hr_worker_id"] == worker_id
            and f["finding_type"] == "role_drift"
            and f["last_seen_run_id"] == result.get("run_id")
        ),
        None,
    )
    fixed = require(
        finding, f"run {result.get('run_id')} recorded no fixed role drift for {worker_id}"
    )
    after = system.app_user(worker["user_principal_name"])
    check(role not in after["roles"], f"{role} is still granted")
    return (
        f"run {result.get('run_id')} found {role} on {worker_id} and removed it "
        f"(finding {fixed['finding_id']})"
    )


def orphan(system: System) -> str:
    """8. An app account with no HR record is reported as a finding."""
    user_name = f"orphan.{uuid.uuid4().hex[:6]}@example.test"
    system.admin("POST", "/users", {"userName": user_name})
    system.log(f"    created {user_name} directly in the app")
    result = system.reconcile()
    findings = system.hub("GET", "/api/console/findings?resolution=open&limit=200")
    finding = next(
        (
            f for f in findings
            if f["finding_type"] == "orphan_account"
            and (f["details"] or {}).get("user_name") == user_name
        ),
        None,
    )  # fmt: skip
    reported = require(finding, f"run {result.get('run_id')} did not report {user_name}")
    check(system.app_user(user_name)["active"], "the orphan was changed; policy is report only")
    return (
        f"run {result.get('run_id')} reported {user_name} as open finding "
        f"{reported['finding_id']}, left as is"
    )


def audit_query(system: System) -> str:
    """9. Answer "who had role X in app Y at time Z" from temporal history."""
    worker = system.pick_worker(lambda p: system.loses_a_role(p, "ENG", "IC1"))
    worker_id = worker["hr_worker_id"]
    before_roles = set(system.expected_roles(worker["department"], worker["job_code"]))
    role = sorted(before_roles - set(system.expected_roles("ENG", "IC1")))[0]
    system.hr("POST", f"/api/workers/{worker_id}/transfer", {"department": "ENG", "job": "IC1"})
    system.ingest_now()
    mover = system.wait_for_event_outcome(worker_id, "mover")
    system.log(f"    {worker_id} moved to ENG/IC1, which does not map {role}")
    # When the hub detected the move, by SQL Server's clock, which also stamps the
    # app's history; the role was removed after that, when the event was applied.
    as_of = str(mover["detected_at"])

    def holders(at: str | None) -> set[str]:
        query = f"role={role}" + (f"&asOf={at}" if at else "")
        report = system.hub("GET", f"/api/reports/role-holders?{query}")
        app = next(a for a in report["apps"] if a["app"] == "downstream-app")
        check(not app.get("error"), f"the report failed: {app.get('error')}")
        return {h["externalId"] for h in app["holders"]}

    then, now = holders(as_of), holders(None)
    check(worker_id in then, f"{worker_id} is missing from the holders of {role} as of {as_of}")
    check(worker_id not in now, f"{worker_id} still holds {role} now")
    return (
        f"{worker_id} held {role} as of {as_of} but not at {utc_now()} "
        f"({len(then)} holders then, {len(now)} now)"
    )


SCENARIOS: dict[str, Scenario] = {
    "joiner": joiner,
    "mover": mover,
    "leaver": leaver,
    "app-down": app_down,
    "duplicate": duplicate_delivery,
    "bad-row": bad_hr_row,
    "drift": drift,
    "orphan": orphan,
    "audit": audit_query,
}

__all__ = ["SCENARIOS", "Scenario", "ScenarioError"]
