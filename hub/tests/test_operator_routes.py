"""Operator endpoints refuse requests another website could send."""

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
