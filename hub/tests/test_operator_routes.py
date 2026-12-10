"""Operator endpoints: cross-site refusal and the console's static files."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import azure.functions as func
import pytest

import function_app


def _route(name: str) -> Callable[[func.HttpRequest], func.HttpResponse]:
    handler: Any = getattr(function_app, name)._function.get_user_function()
    return handler  # type: ignore[no-any-return]


@pytest.mark.parametrize(
    ("name", "route_params"),
    [
        ("ingest_now", {}),
        ("reconcile_now", {}),
        ("resolve_finding", {"finding_id": "1", "action": "accept"}),
        ("redeliver_event", {"event_id": "1"}),
        ("resend_dead_letter", {"subscription": "app-provisioner", "message_id": "m1"}),
    ],
)
@pytest.mark.parametrize("content_type", [None, "text/plain", "application/x-www-form-urlencoded"])
def test_operator_posts_need_a_json_content_type(
    name: str, route_params: dict[str, str], content_type: str | None
) -> None:
    headers = {"Content-Type": content_type} if content_type else {}
    request = func.HttpRequest(
        "POST", "http://localhost/api/x", body=b'{"note": "x"}', headers=headers,
        route_params=route_params,
    )  # fmt: skip
    response = _route(name)(request)
    assert response.status_code == 415


@pytest.mark.parametrize(
    "path", ["../function_app.py", "..%2Ffunction_app.py", "missing.js", "../host.json"]
)
def test_console_serves_only_its_own_files(path: str) -> None:
    request = func.HttpRequest(
        "GET", f"http://localhost/console/{path}", body=b"", route_params={"file": path}
    )
    assert _route("console_page")(request).status_code == 404


def test_console_serves_its_page() -> None:
    request = func.HttpRequest("GET", "http://localhost/console/", body=b"", route_params={})
    response = _route("console_page")(request)
    assert response.status_code == 200
    assert b"Operator console" in response.get_body()
