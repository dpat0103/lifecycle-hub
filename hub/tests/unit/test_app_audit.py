"""Reading an app's audit API."""

from __future__ import annotations

from datetime import UTC, datetime

import httpx
import pytest

from lifecycle.app_audit import AppAuditError, audit_base_url, role_holders
from lifecycle.hub_store import AppRow

_APP = AppRow(1, "downstream-app", "Downstream App", "http://app.test:5281/scim/v2/")


def test_audit_url_sits_next_to_scim() -> None:
    assert audit_base_url(_APP) == "http://app.test:5281"
    assert audit_base_url(AppRow(2, "x", "X", "http://other.test")) == "http://other.test"


def test_asks_for_the_role_at_the_instant() -> None:
    seen: list[httpx.Request] = []

    def handle(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"count": 0, "holders": []})

    as_of = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)
    body = role_holders(_APP, "tok", "app.user", as_of, True, transport=httpx.MockTransport(handle))
    assert body["holders"] == []
    request = seen[0]
    assert request.url.path == "/api/audit/role-holders"
    assert request.url.params["role"] == "app.user"
    assert request.url.params["asOf"] == "2026-12-01T09:00:00+00:00"
    assert request.url.params["includeInactive"] == "true"
    assert request.headers["Authorization"] == "Bearer tok"


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(500, text="boom"),
        httpx.Response(200, text="<html>"),
        httpx.Response(200, json={"unexpected": True}),
    ],
)
def test_failures_are_reported_as_audit_errors(response: httpx.Response) -> None:
    transport = httpx.MockTransport(lambda request: response)
    with pytest.raises(AppAuditError):
        role_holders(_APP, None, "app.user", None, transport=transport)
