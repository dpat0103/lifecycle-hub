"""Planning and applying a person's desired state to one app account."""

from __future__ import annotations

from typing import Any

import pytest

from core.model import EmploymentStatus
from core.provisioning import Action, desired_account
from lifecycle.provisioner import apply_desired_state
from lifecycle.scim_client import ScimPermanentError
from tests.fakes import FakeScimApp


def _person(**changes: Any) -> dict[str, Any]:
    person = {
        "hr_worker_id": "W000001",
        "given_name": "Ava",
        "family_name": "Lind",
        "user_principal_name": "ava.lind@example.test",
        "status": "active",
        "department": "ENG",
        "job_code": "IC2",
    }
    return person | changes


def _apply(app: FakeScimApp, person: dict[str, Any], roles: tuple[str, ...]) -> Any:
    desired = desired_account(EmploymentStatus(person["status"]), roles)
    return apply_desired_state(app.client(), person, desired, "corr-1")


def test_joiner_gets_an_account_with_mapped_roles() -> None:
    app = FakeScimApp()
    applied = _apply(app, _person(), ("app.user", "deploy.engineer"))
    assert applied.action is Action.CREATE
    user = app.by_external_id("W000001")
    assert user is not None
    assert user.roles == {"app.user", "deploy.engineer"}
    assert user.active


def test_mover_gains_new_roles_and_loses_old_ones_in_one_patch() -> None:
    app = FakeScimApp()
    app.add_user("ava.lind@example.test", "W000001", ["app.user", "deploy.engineer"])
    applied = _apply(app, _person(department="FIN"), ("app.user", "reports.editor"))
    assert applied.action is Action.UPDATE_ROLES
    assert applied.granted == ("reports.editor",)
    assert applied.revoked == ("deploy.engineer",)
    user = app.by_external_id("W000001")
    assert user is not None and user.roles == {"app.user", "reports.editor"}
    assert len(app.writes()) == 1


def test_leaver_is_deactivated_and_keeps_roles() -> None:
    app = FakeScimApp()
    app.add_user("ava.lind@example.test", "W000001", ["app.user"])
    applied = _apply(app, _person(status="terminated"), ())
    assert applied.action is Action.DEACTIVATE
    user = app.by_external_id("W000001")
    assert user is not None and not user.active and user.roles == {"app.user"}


def test_leaver_without_an_account_needs_nothing() -> None:
    app = FakeScimApp()
    applied = _apply(app, _person(status="terminated"), ())
    assert applied.action is Action.NO_CHANGE
    assert app.writes() == []


def test_rehire_reactivates_with_the_new_roles() -> None:
    app = FakeScimApp()
    app.add_user("ava.lind@example.test", "W000001", ["app.user", "deploy.engineer"], active=False)
    applied = _apply(app, _person(department="SUP"), ("app.user", "tickets.agent"))
    assert applied.action is Action.REACTIVATE
    user = app.by_external_id("W000001")
    assert user is not None and user.active and user.roles == {"app.user", "tickets.agent"}


def test_applying_the_same_state_twice_changes_nothing() -> None:
    app = FakeScimApp()
    _apply(app, _person(), ("app.user",))
    applied = _apply(app, _person(), ("app.user",))
    assert applied.action is Action.NO_CHANGE
    assert len(app.writes()) == 1


def test_account_without_external_id_is_adopted() -> None:
    app = FakeScimApp()
    app.add_user("Ava.Lind@example.test", None, ["app.user"])
    applied = _apply(app, _person(), ("app.user",))
    assert applied.adopted
    user = app.by_external_id("W000001")
    assert user is not None and user.roles == {"app.user"}


def test_account_of_another_worker_is_never_touched() -> None:
    app = FakeScimApp()
    app.add_user("ava.lind@example.test", "W999999", ["app.user"])
    with pytest.raises(ScimPermanentError, match="W999999"):
        _apply(app, _person(), ("app.user",))
    assert app.writes() == []
