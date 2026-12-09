"""Reconciliation comparison: actual state of each system against HR.

Pure comparison only. The reconciler in the hub reads HR, the directory and
each app, calls these functions and acts on the findings according to
:data:`REMEDIATION_POLICY` (ADR 0013).

Accounts are matched to workers by the account's externalId (the hub sends the
HR worker ID). Only an account with no externalId may be matched by userName
equal to the worker's work email: an account whose externalId names someone
else must never be matched to this worker, because auto-remediation would then
change the wrong person's access. An account claimed by nobody is an orphan.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from enum import StrEnum

from core.model import EmploymentStatus


class FindingType(StrEnum):
    """Kinds of drift reconciliation can find."""

    ORPHAN_ACCOUNT = "orphan_account"
    LEAVER_ACTIVE = "leaver_active"
    ROLE_DRIFT = "role_drift"
    MISSING_ACCOUNT = "missing_account"
    DIRECTORY_MISMATCH = "directory_mismatch"


class Remediation(StrEnum):
    """What reconciliation does with a finding."""

    REPORT = "report"
    AUTO_REMEDIATE = "auto_remediate"


REMEDIATION_POLICY: Mapping[FindingType, Remediation] = {
    FindingType.ORPHAN_ACCOUNT: Remediation.REPORT,
    FindingType.MISSING_ACCOUNT: Remediation.REPORT,
    # The directory is read-only until AGENTS.md Section 9 item 8 is decided.
    FindingType.DIRECTORY_MISMATCH: Remediation.REPORT,
    FindingType.ROLE_DRIFT: Remediation.AUTO_REMEDIATE,
    FindingType.LEAVER_ACTIVE: Remediation.AUTO_REMEDIATE,
}


@dataclass(frozen=True)
class HrWorker:
    """The HR facts reconciliation needs about one worker."""

    worker_id: str
    work_email: str
    status: EmploymentStatus
    department: str
    job_code: str


@dataclass(frozen=True)
class ObservedAccount:
    """An account as one app reports it over SCIM."""

    account_id: str
    user_name: str
    external_id: str | None
    active: bool
    roles: frozenset[str]


@dataclass(frozen=True)
class DirectoryAccount:
    """A user account as the directory reports it."""

    object_id: str
    user_principal_name: str
    enabled: bool


@dataclass(frozen=True)
class Finding:
    """One difference between actual and desired state.

    ``subject_key`` says what the finding is about: the HR worker ID, or
    ``account:<id>`` for an app account with no HR record, or
    ``directory:<object id>`` for a directory account with no HR record.
    """

    finding_type: FindingType
    subject_key: str
    worker_id: str | None
    account_id: str | None
    details: Mapping[str, object] = field(default_factory=dict)

    @property
    def remediation(self) -> Remediation:
        """What the policy says to do with this finding."""
        return REMEDIATION_POLICY[self.finding_type]


def compare_app(
    workers: Iterable[HrWorker],
    accounts: Iterable[ObservedAccount],
    roles_for: Callable[[str, str], tuple[str, ...]],
) -> list[Finding]:
    """Compare one app's accounts with HR.

    Args:
        workers: Every HR worker.
        accounts: Every account the app reports.
        roles_for: Desired roles for a department and job code in this app.

    Returns:
        Findings ordered by type and subject.
    """
    by_worker_id: dict[str, ObservedAccount] = {}
    unlinked_by_user_name: dict[str, ObservedAccount] = {}
    every_account: dict[str, ObservedAccount] = {}
    for observed in sorted(accounts, key=lambda a: a.account_id):
        every_account[observed.account_id] = observed
        if observed.external_id:
            # The app enforces a unique externalId; if two accounts still share
            # one, the first is matched and the other is reported as an orphan.
            by_worker_id.setdefault(observed.external_id.upper(), observed)
        else:
            unlinked_by_user_name.setdefault(observed.user_name.lower(), observed)

    findings: list[Finding] = []
    matched: set[str] = set()
    for worker in workers:
        account = by_worker_id.get(worker.worker_id.upper())
        if account is None:
            candidate = unlinked_by_user_name.get(worker.work_email.lower())
            if candidate is not None and candidate.account_id not in matched:
                account = candidate
        if account is not None:
            matched.add(account.account_id)
        findings.extend(_compare_worker(worker, account, roles_for))

    for account_id, orphan in every_account.items():
        if account_id not in matched:
            findings.append(
                Finding(
                    FindingType.ORPHAN_ACCOUNT,
                    f"account:{account_id}",
                    worker_id=None,
                    account_id=account_id,
                    details={
                        "user_name": orphan.user_name,
                        "external_id": orphan.external_id,
                        "active": orphan.active,
                    },
                )
            )
    return sorted(findings, key=lambda f: (f.finding_type.value, f.subject_key))


def _compare_worker(
    worker: HrWorker,
    account: ObservedAccount | None,
    roles_for: Callable[[str, str], tuple[str, ...]],
) -> list[Finding]:
    if not worker.status.is_employed:
        if account is not None and account.active:
            return [
                Finding(
                    FindingType.LEAVER_ACTIVE,
                    worker.worker_id,
                    worker.worker_id,
                    account.account_id,
                    {"user_name": account.user_name},
                )
            ]
        return []

    # An employed worker whose account is inactive has no working access, so it
    # counts as missing and is reported (ADR 0013), not reactivated automatically.
    if account is None or not account.active:
        reason = "no account" if account is None else "account is inactive"
        return [
            Finding(
                FindingType.MISSING_ACCOUNT,
                worker.worker_id,
                worker.worker_id,
                account.account_id if account else None,
                {"reason": reason, "work_email": worker.work_email},
            )
        ]

    desired = frozenset(roles_for(worker.department, worker.job_code))
    if account.roles == desired:
        return []
    return [
        Finding(
            FindingType.ROLE_DRIFT,
            worker.worker_id,
            worker.worker_id,
            account.account_id,
            {
                "unexpected_roles": sorted(account.roles - desired),
                "missing_roles": sorted(desired - account.roles),
                "desired_roles": sorted(desired),
            },
        )
    ]


def compare_directory(
    workers: Iterable[HrWorker], directory_accounts: Iterable[DirectoryAccount]
) -> list[Finding]:
    """Compare the directory with HR.

    An employed worker needs an enabled directory account; a terminated worker
    must not have an enabled one; a directory account with no HR worker is
    reported too.

    Returns:
        Findings of type ``directory_mismatch`` ordered by subject.
    """
    accounts = {a.user_principal_name.lower(): a for a in directory_accounts}
    findings: list[Finding] = []
    seen: set[str] = set()
    for worker in workers:
        upn = worker.work_email.lower()
        account = accounts.get(upn)
        if account is not None:
            seen.add(upn)
        problem: str | None = None
        if worker.status.is_employed and account is None:
            problem = "employed in HR but has no directory account"
        elif worker.status.is_employed and account is not None and not account.enabled:
            problem = "employed in HR but the directory account is disabled"
        elif not worker.status.is_employed and account is not None and account.enabled:
            problem = "terminated in HR but the directory account is enabled"
        if problem:
            findings.append(
                Finding(
                    FindingType.DIRECTORY_MISMATCH,
                    worker.worker_id,
                    worker.worker_id,
                    None,
                    {"problem": problem, "user_principal_name": upn},
                )
            )
    for upn, account in accounts.items():
        if upn not in seen:
            findings.append(
                Finding(
                    FindingType.DIRECTORY_MISMATCH,
                    f"directory:{account.object_id}",
                    None,
                    None,
                    {"problem": "directory account has no HR record", "user_principal_name": upn},
                )
            )
    return sorted(findings, key=lambda f: f.subject_key)
