"""Provisioning plans: what to change in one app to reach the desired state.

The provisioner and reconciliation both use this, so an event and a later
remediation make the same change in the same order. Plans converge on the
desired state from whatever the app holds now, which is why applying the same
event twice changes nothing the second time.

Ordering follows ADR 0012:

* Leaver: deactivate first and leave the roles in place as evidence.
* Mover: add the new roles, then remove the old ones, in one request.
* Rehire: set the roles first, then reactivate, so the account is never active
  with stale roles.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum

from core.model import EmploymentStatus


class Action(StrEnum):
    """The main effect of a plan, recorded on ``provisioning_operation``."""

    CREATE = "create"
    UPDATE_ROLES = "update_roles"
    DEACTIVATE = "deactivate"
    REACTIVATE = "reactivate"
    NO_CHANGE = "no_change"


@dataclass(frozen=True)
class DesiredAccount:
    """What an account should look like.

    ``roles`` is None when the roles must be left as they are, which is the case
    for a deactivated leaver.
    """

    active: bool
    roles: frozenset[str] | None


@dataclass(frozen=True)
class ActualAccount:
    """What an app reports for an account now."""

    account_id: str
    active: bool
    roles: frozenset[str]


@dataclass(frozen=True)
class PatchOperation:
    """One SCIM PATCH operation (RFC 7644 Section 3.5.2)."""

    op: str
    path: str
    value: object = None

    def to_scim(self) -> dict[str, object]:
        """The operation as a SCIM JSON object."""
        operation: dict[str, object] = {"op": self.op, "path": self.path}
        if self.value is not None:
            operation["value"] = self.value
        return operation


@dataclass(frozen=True)
class ProvisioningPlan:
    """The change to make in one app. ``create_roles`` is only used by CREATE."""

    action: Action
    patch_operations: tuple[PatchOperation, ...] = ()
    create_roles: tuple[str, ...] = ()
    granted: tuple[str, ...] = field(default=())
    revoked: tuple[str, ...] = field(default=())


def desired_account(status: EmploymentStatus, mapped_roles: tuple[str, ...]) -> DesiredAccount:
    """The desired account for a person with this status and mapped roles."""
    if status.is_employed:
        return DesiredAccount(active=True, roles=frozenset(mapped_roles))
    return DesiredAccount(active=False, roles=None)


def plan_account_change(desired: DesiredAccount, actual: ActualAccount | None) -> ProvisioningPlan:
    """Plan the change that takes an account from ``actual`` to ``desired``.

    Args:
        desired: The state HR and the role mapping call for.
        actual: The account as the app reports it, or None when it has none.

    Returns:
        The plan. Its action is NO_CHANGE when the account already matches.
    """
    if actual is None:
        if not desired.active:
            return ProvisioningPlan(Action.NO_CHANGE)
        roles = tuple(sorted(desired.roles or ()))
        return ProvisioningPlan(Action.CREATE, create_roles=roles, granted=roles)

    if not desired.active:
        if not actual.active:
            return ProvisioningPlan(Action.NO_CHANGE)
        return ProvisioningPlan(
            Action.DEACTIVATE, patch_operations=(PatchOperation("replace", "active", False),)
        )

    granted: tuple[str, ...] = ()
    revoked: tuple[str, ...] = ()
    if desired.roles is not None:
        granted = tuple(sorted(desired.roles - actual.roles))
        revoked = tuple(sorted(actual.roles - desired.roles))

    operations: list[PatchOperation] = []
    if granted:
        operations.append(PatchOperation("add", "roles", [{"value": role} for role in granted]))
    operations.extend(PatchOperation("remove", role_value_path(role)) for role in revoked)

    if not actual.active:
        operations.append(PatchOperation("replace", "active", True))
        action = Action.REACTIVATE
    elif operations:
        action = Action.UPDATE_ROLES
    else:
        action = Action.NO_CHANGE
    return ProvisioningPlan(action, tuple(operations), granted=granted, revoked=revoked)


def role_value_path(role: str) -> str:
    """SCIM path selecting one role, with the value escaped as a SCIM string."""
    escaped = role.replace("\\", "\\\\").replace('"', '\\"')
    return f'roles[value eq "{escaped}"]'


def is_stale(event_version: int, last_applied_version: int | None) -> bool:
    """Whether an event is older than the last one applied for the person (ADR 0006).

    An event with the same version as the last applied one is not stale: it is a
    duplicate, and the plan for it will be NO_CHANGE.
    """
    return last_applied_version is not None and event_version < last_applied_version
