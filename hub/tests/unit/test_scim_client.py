"""The SCIM client sorts failures into transient and permanent."""

from __future__ import annotations

import httpx
import pytest

from core.provisioning import PatchOperation
from lifecycle.scim_client import (
    ScimClient,
    ScimConflictError,
    ScimPermanentError,
    ScimTransientError,
)
from tests.fakes import FakeScimApp


def _client_returning(status: int, body: object = None) -> ScimClient:
    def handle(request: httpx.Request) -> httpx.Response:
        return httpx.Response(status, json=body if body is not None else {"detail": "x"})

    return ScimClient("http://app.test/scim/v2", "t", transport=httpx.MockTransport(handle))


@pytest.mark.parametrize("status", [401, 403, 404, 408, 429, 500, 502, 503, 504])
def test_outages_and_credential_problems_are_transient(status: int) -> None:
    with pytest.raises(ScimTransientError) as caught:
        _client_returning(status).find_by_external_id("W1")
    assert caught.value.status == status


@pytest.mark.parametrize("status", [400, 422])
def test_refusals_are_permanent(status: int) -> None:
    with pytest.raises(ScimPermanentError) as caught:
        _client_returning(status).find_by_external_id("W1")
    assert not isinstance(caught.value, ScimTransientError)


def test_conflict_is_its_own_permanent_error() -> None:
    with pytest.raises(ScimConflictError):
        _client_returning(409).create_user(
            external_id="W1", user_name="a@example.test", given_name="A", family_name="B",
            email="a@example.test", roles=[],
        )  # fmt: skip


def test_a_search_that_is_not_a_list_response_is_never_read_as_no_user() -> None:
    # A gateway answering 200 with its own page must not look like "no such
    # user", or a leaver would be recorded as done with their account active.
    with pytest.raises(ScimTransientError, match="ListResponse"):
        _client_returning(200, {"message": "welcome"}).find_by_external_id("W1")


def test_a_body_that_is_not_json_is_transient() -> None:
    def handle(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text="<html>maintenance</html>")

    client = ScimClient("http://app.test/scim/v2", "t", transport=httpx.MockTransport(handle))
    with pytest.raises(ScimTransientError, match="not JSON"):
        client.find_by_user_name("a@example.test")


def test_a_created_user_without_an_id_is_transient() -> None:
    with pytest.raises(ScimTransientError, match="not a SCIM User"):
        _client_returning(201, {"userName": "a@example.test"}).create_user(
            external_id="W1", user_name="a@example.test", given_name="A", family_name="B",
            email="a@example.test", roles=[],
        )  # fmt: skip


def test_network_failure_is_transient() -> None:
    app = FakeScimApp()
    app.down = True
    with pytest.raises(ScimTransientError, match="ConnectError"):
        app.client().find_by_user_name("a@example.test")


def test_patch_of_a_missing_user_is_permanent() -> None:
    with pytest.raises(ScimPermanentError, match="not found"):
        FakeScimApp().client().patch_user("nope", [PatchOperation("replace", "active", False)])


def test_sends_bearer_token_and_correlation_id() -> None:
    app = FakeScimApp()
    app.client().find_by_external_id("W1", correlation_id="abc-123")
    request = app.requests[0]
    assert request.headers["Authorization"] == "Bearer test-token"
    assert request.headers["X-Correlation-ID"] == "abc-123"
    assert request.url.params["filter"] == 'externalId eq "W1"'


def test_filter_values_are_escaped() -> None:
    app = FakeScimApp()
    app.client().find_by_user_name('a"b@example.test')
    assert app.requests[0].url.params["filter"] == 'userName eq "a\\"b@example.test"'


def test_list_users_reads_every_page() -> None:
    app = FakeScimApp()
    for n in range(450):
        app.add_user(f"user{n:03}@example.test", f"W{n:06}")
    users = app.client().list_users()
    assert len(users) == 450
    assert len({u.id for u in users}) == 450
    assert len(app.requests) == 3


def test_create_and_patch_round_trip() -> None:
    app = FakeScimApp()
    client = app.client()
    created = client.create_user(
        external_id="W1", user_name="a@example.test", given_name="A", family_name="B",
        email="a@example.test", roles=["app.user"],
    )  # fmt: skip
    assert created.roles == {"app.user"}
    assert created.active
    patched = client.patch_user(
        created.id,
        [
            PatchOperation("add", "roles", [{"value": "x.y"}]),
            PatchOperation("replace", "active", False),
        ],
    )
    assert patched.roles == {"app.user", "x.y"}
    assert not patched.active
