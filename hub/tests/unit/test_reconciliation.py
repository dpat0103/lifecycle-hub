"""Reconciliation comparison and remediation policy (ADR 0013)."""

from __future__ import annotations

from collections.abc import Sequence

from core.model import EmploymentStatus
from core.reconciliation import (
    DirectoryAccount,
    Finding,
    FindingType,
    HrWorker,
    ObservedAccount,
    Remediation,
    compare_app,
    compare_directory,
)


def worker(worker_id: str, status: EmploymentStatus = EmploymentStatus.ACTIVE) -> HrWorker:
    return HrWorker(worker_id, f"{worker_id.lower()}@example.test", status, "ENG", "IC1")


def account(
    account_id: str,
    worker_id: str | None,
    *roles: str,
    active: bool = True,
    user_name: str | None = None,
) -> ObservedAccount:
    name = user_name or f"{(worker_id or account_id).lower()}@example.test"
    return ObservedAccount(account_id, name, worker_id, active, frozenset(roles))


def roles_for(department: str, job_code: str) -> tuple[str, ...]:
    return ("app.user", "deploy.engineer") if department == "ENG" else ("app.user",)


def types(findings: Sequence[Finding]) -> list[tuple[str, str]]:
    return [(f.finding_type.value, f.subject_key) for f in findings]


def test_matching_state_has_no_findings() -> None:
    findings = compare_app(
        [worker("W1")], [account("a1", "W1", "app.user", "deploy.engineer")], roles_for
    )
    assert findings == []


def test_account_with_no_hr_record_is_an_orphan_to_report() -> None:
    findings = compare_app(
        [], [account("a9", None, "app.user", user_name="ghost@example.test")], roles_for
    )
    assert types(findings) == [("orphan_account", "account:a9")]
    assert findings[0].remediation is Remediation.REPORT


def test_terminated_worker_with_active_account_is_an_active_leaver_to_fix() -> None:
    findings = compare_app(
        [worker("W1", EmploymentStatus.TERMINATED)], [account("a1", "W1", "app.user")], roles_for
    )
    assert types(findings) == [("leaver_active", "W1")]
    assert findings[0].remediation is Remediation.AUTO_REMEDIATE


def test_terminated_worker_with_inactive_account_is_fine() -> None:
    findings = compare_app(
        [worker("W1", EmploymentStatus.TERMINATED)],
        [account("a1", "W1", "app.user", active=False)],
        roles_for,
    )
    assert findings == []


def test_role_granted_directly_in_the_app_is_drift_to_fix() -> None:
    findings = compare_app(
        [worker("W1")],
        [account("a1", "W1", "app.user", "deploy.engineer", "finance.admin")],
        roles_for,
    )
    assert types(findings) == [("role_drift", "W1")]
    assert findings[0].details["unexpected_roles"] == ["finance.admin"]
    assert findings[0].details["missing_roles"] == []
    assert findings[0].remediation is Remediation.AUTO_REMEDIATE


def test_missing_role_is_drift() -> None:
    findings = compare_app([worker("W1")], [account("a1", "W1", "app.user")], roles_for)
    assert findings[0].details["missing_roles"] == ["deploy.engineer"]


def test_employed_worker_with_no_account_is_missing_and_reported() -> None:
    findings = compare_app([worker("W1")], [], roles_for)
    assert types(findings) == [("missing_account", "W1")]
    assert findings[0].remediation is Remediation.REPORT


def test_employed_worker_with_inactive_account_is_missing() -> None:
    findings = compare_app([worker("W1")], [account("a1", "W1", active=False)], roles_for)
    assert types(findings) == [("missing_account", "W1")]
    assert findings[0].details["reason"] == "account is inactive"


def test_account_without_external_id_is_matched_by_user_name() -> None:
    findings = compare_app(
        [worker("W1")],
        [account("a1", None, "app.user", "deploy.engineer", user_name="W1@EXAMPLE.TEST")],
        roles_for,
    )
    assert findings == []


def test_directory_mismatches_are_reported() -> None:
    workers = [
        worker("W1"),
        worker("W2"),
        worker("W3", EmploymentStatus.TERMINATED),
        worker("W4"),
    ]
    directory = [
        DirectoryAccount("o2", "w2@example.test", enabled=False),
        DirectoryAccount("o3", "w3@example.test", enabled=True),
        DirectoryAccount("o4", "w4@example.test", enabled=True),
        DirectoryAccount("o9", "svc@example.test", enabled=True),
    ]
    findings = compare_directory(workers, directory)
    assert types(findings) == [
        ("directory_mismatch", "W1"),
        ("directory_mismatch", "W2"),
        ("directory_mismatch", "W3"),
        ("directory_mismatch", "directory:o9"),
    ]
    assert all(f.remediation is Remediation.REPORT for f in findings)
    assert FindingType.DIRECTORY_MISMATCH in {f.finding_type for f in findings}


def test_user_name_fallback_never_takes_an_account_that_belongs_to_someone_else() -> None:
    # W1 owns a1 by externalId, but a1's userName is W2's email. W2 is terminated.
    a1 = account("a1", "W1", "app.user", "deploy.engineer", user_name="w2@example.test")
    findings = compare_app(
        [worker("W1"), worker("W2", EmploymentStatus.TERMINATED)], [a1], roles_for
    )
    assert findings == []


def test_worker_ids_match_external_ids_without_regard_to_case() -> None:
    findings = compare_app(
        [worker("W1")], [account("a1", "w1", "app.user", "deploy.engineer")], roles_for
    )
    assert findings == []


def test_second_account_with_the_same_external_id_is_an_orphan() -> None:
    findings = compare_app(
        [worker("W1")],
        [
            account("a1", "W1", "app.user", "deploy.engineer"),
            account("a2", "W1", "app.user", "deploy.engineer", user_name="copy@example.test"),
        ],
        roles_for,
    )
    assert types(findings) == [("orphan_account", "account:a2")]
