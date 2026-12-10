"""Test doubles for the hub's boundaries: an in-memory SCIM app and a publisher.

The fake SCIM app answers through ``httpx.MockTransport``, so tests exercise the
real ``ScimClient``, including its error handling, without a network.
"""

from __future__ import annotations

import json
import re
import uuid
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

import httpx

from lifecycle.events import LifecycleEventMessage
from lifecycle.scim_client import ScimClient

_FILTER = re.compile(r'^(userName|externalId) eq "(.*)"$')
_ROLE_PATH = re.compile(r'^roles\[value eq "(.*)"\]$')


@dataclass
class FakeUser:
    id: str
    user_name: str
    external_id: str | None
    active: bool = True
    roles: set[str] = field(default_factory=set)

    def resource(self) -> dict[str, Any]:
        body: dict[str, Any] = {
            "schemas": ["urn:ietf:params:scim:schemas:core:2.0:User"],
            "id": self.id,
            "userName": self.user_name,
            "active": self.active,
            "roles": [{"value": r} for r in sorted(self.roles)],
        }
        if self.external_id is not None:
            body["externalId"] = self.external_id
        return body


class FakeScimApp:
    """An in-memory SCIM app with switches to simulate outages and refusals."""

    def __init__(self) -> None:
        self.users: dict[str, FakeUser] = {}
        self.down = False
        self.refuse_writes_with: int | None = None
        self.requests: list[httpx.Request] = []

    def client(self, *_: object) -> ScimClient:
        return ScimClient(
            "http://app.test/scim/v2", "test-token", transport=httpx.MockTransport(self.handle)
        )

    def add_user(
        self,
        user_name: str,
        external_id: str | None,
        roles: Sequence[str] = (),
        active: bool = True,
    ) -> FakeUser:
        user = FakeUser(str(uuid.uuid4()), user_name, external_id, active, set(roles))
        self.users[user.id] = user
        return user

    def by_external_id(self, external_id: str) -> FakeUser | None:
        return next((u for u in self.users.values() if u.external_id == external_id), None)

    def writes(self) -> list[httpx.Request]:
        return [r for r in self.requests if r.method in ("POST", "PATCH")]

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if self.down:
            raise httpx.ConnectError("connection refused", request=request)
        if request.method in ("POST", "PATCH") and self.refuse_writes_with:
            return _error(self.refuse_writes_with, "refused by the test")
        path = request.url.path.removeprefix("/scim/v2")
        if path == "/Users" and request.method == "GET":
            return self._list(request)
        if path == "/Users" and request.method == "POST":
            return self._create(json.loads(request.content))
        match = re.fullmatch(r"/Users/([^/]+)", path)
        if match and request.method == "PATCH":
            return self._patch(match.group(1), json.loads(request.content))
        return _error(404, "not found")

    def _list(self, request: httpx.Request) -> httpx.Response:
        users = sorted(self.users.values(), key=lambda u: u.user_name)
        text = request.url.params.get("filter")
        if text:
            match = _FILTER.match(text)
            assert match, text
            attribute, value = match.groups()
            if attribute == "userName":
                users = [u for u in users if u.user_name.lower() == value.lower()]
            else:
                users = [u for u in users if u.external_id == value]
        start = int(request.url.params.get("startIndex", "1"))
        count = int(request.url.params.get("count", "100"))
        page = users[start - 1 : start - 1 + count]
        return httpx.Response(
            200,
            json={
                "totalResults": len(users),
                "startIndex": start,
                "itemsPerPage": len(page),
                "Resources": [u.resource() for u in page],
            },
        )

    def _create(self, body: dict[str, Any]) -> httpx.Response:
        taken = any(
            u.user_name.lower() == body["userName"].lower()
            or (u.external_id and u.external_id == body.get("externalId"))
            for u in self.users.values()
        )
        if taken:
            return _error(409, "uniqueness")
        user = self.add_user(
            body["userName"],
            body.get("externalId"),
            [r["value"] for r in body.get("roles", [])],
            bool(body.get("active", True)),
        )
        return httpx.Response(201, json=user.resource())

    def _patch(self, user_id: str, body: dict[str, Any]) -> httpx.Response:
        user = self.users.get(user_id)
        if user is None:
            return _error(404, "not found")
        for op in body["Operations"]:
            kind, path, value = op["op"].lower(), op.get("path", ""), op.get("value")
            if path == "roles" and kind == "add":
                user.roles |= {r["value"] for r in value}
            elif kind == "remove" and (match := _ROLE_PATH.match(path)):
                user.roles.discard(match.group(1))
            elif path == "active" and kind == "replace":
                user.active = bool(value)
            elif path == "externalId" and kind == "replace":
                user.external_id = str(value)
            else:
                return _error(400, f"unsupported operation {op}")
        return httpx.Response(200, json=user.resource())


def _error(status: int, detail: str) -> httpx.Response:
    return httpx.Response(
        status,
        json={
            "schemas": ["urn:ietf:params:scim:api:messages:2.0:Error"],
            "status": str(status),
            "detail": detail,
        },
    )


class FakePublisher:
    """Collects published messages instead of sending them."""

    def __init__(self) -> None:
        self.messages: list[LifecycleEventMessage] = []
        self.fail = False

    def publish(self, messages: Sequence[LifecycleEventMessage]) -> None:
        if self.fail:
            raise ConnectionError("Service Bus is down (test)")
        self.messages.extend(messages)
