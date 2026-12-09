"""Provisioning plans (ADR 0012) and the ordering check (ADR 0006)."""

from __future__ import annotations

from core.model import EmploymentStatus
from core.provisioning import (
    Action,
    ActualAccount,
    DesiredAccount,
    PatchOperation,
    desired_account,
    is_stale,
    plan_account_change,
    role_value_path,
)


def desired(*roles: str, active: bool = True) -> DesiredAccount:
    return DesiredAccount(active=active, roles=frozenset(roles) if active else None)


def actual(*roles: str, active: bool = True) -> ActualAccount:
    return ActualAccount(account_id="acc-1", active=active, roles=frozenset(roles))


def test_employed_person_should_be_active_with_mapped_roles() -> None:
    assert desired_account(EmploymentStatus.ACTIVE, ("a", "b")) == DesiredAccount(
        True, frozenset({"a", "b"})
    )


def test_terminated_person_should_be_inactive_and_keep_roles() -> None:
    assert desired_account(EmploymentStatus.TERMINATED, ("a",)) == DesiredAccount(False, None)


def test_joiner_without_account_is_created_with_sorted_roles() -> None:
    plan = plan_account_change(desired("b", "a"), None)
    assert plan.action is Action.CREATE
    assert plan.create_roles == ("a", "b")
    assert plan.patch_operations == ()


def test_leaver_without_account_needs_nothing() -> None:
    assert plan_account_change(desired(active=False), None).action is Action.NO_CHANGE


def test_leaver_is_deactivated_and_roles_are_left_in_place() -> None:
    plan = plan_account_change(desired(active=False), actual("a", "b"))
    assert plan.action is Action.DEACTIVATE
    assert plan.patch_operations == (PatchOperation("replace", "active", False),)


def test_leaver_already_inactive_needs_nothing() -> None:
    plan = plan_account_change(desired(active=False), actual("a", active=False))
    assert plan.action is Action.NO_CHANGE


def test_mover_gets_new_roles_before_old_roles_are_removed() -> None:
    plan = plan_account_change(desired("app.user", "finance"), actual("app.user", "deploy"))
    assert plan.action is Action.UPDATE_ROLES
    assert [op.to_scim() for op in plan.patch_operations] == [
        {"op": "add", "path": "roles", "value": [{"value": "finance"}]},
        {"op": "remove", "path": 'roles[value eq "deploy"]'},
    ]
    assert plan.granted == ("finance",)
    assert plan.revoked == ("deploy",)


def test_rehire_fixes_roles_then_reactivates() -> None:
    plan = plan_account_change(
        desired("app.user", "crm"), actual("app.user", "deploy", active=False)
    )
    assert plan.action is Action.REACTIVATE
    ops = [op.to_scim() for op in plan.patch_operations]
    assert ops[0]["op"] == "add"
    assert ops[1]["op"] == "remove"
    assert ops[-1] == {"op": "replace", "path": "active", "value": True}


def test_reactivation_with_same_roles_only_flips_active() -> None:
    plan = plan_account_change(desired("a"), actual("a", active=False))
    assert plan.action is Action.REACTIVATE
    assert plan.patch_operations == (PatchOperation("replace", "active", True),)


def test_account_already_matching_needs_nothing() -> None:
    assert plan_account_change(desired("a", "b"), actual("b", "a")).action is Action.NO_CHANGE


def test_applying_a_plan_then_planning_again_needs_nothing() -> None:
    want = desired("app.user", "finance")
    first = plan_account_change(want, actual("app.user", "deploy"))
    after = actual(*(set(("app.user", "deploy")) | set(first.granted)) - set(first.revoked))
    assert plan_account_change(want, after).action is Action.NO_CHANGE


def test_event_older_than_last_applied_is_stale() -> None:
    assert is_stale(3, 5)


def test_same_or_newer_version_or_nothing_applied_is_not_stale() -> None:
    assert not is_stale(5, 5)
    assert not is_stale(6, 5)
    assert not is_stale(1, None)


def test_role_names_are_escaped_in_scim_paths() -> None:
    assert role_value_path('odd"role\\x') == 'roles[value eq "odd\\"role\\\\x"]'
