"""SCIM 2.0 client the hub uses to provision downstream apps (ADR 0002).

Failures are sorted into two kinds, because they need opposite handling:

* Transient: the app is down, slow, overloaded or erroring (network errors,
  408, 429, 5xx), or answered with something that is not SCIM. Retrying later
  can succeed, so the provisioner retries and, if it keeps failing, the
  message ends in the dead-letter queue where an operator can resend it.
* Permanent: the app understood the request and refused it (other 4xx).
  Retrying the same request cannot help, so the failure is recorded instead.

401 and 403 count as transient. They mean the hub's credentials or the app's
hosting are wrong (an expired token, or a stopped App Service, which answers
403), not that this change is invalid, so the change must not be dropped: it
waits in the dead-letter queue until the cause is fixed and it is resent.

A 404 means "no such user" only for a single user's URL. A 404 from the Users
collection means the hub is talking to the wrong URL or a gateway in front of
the app, and reading it as "no accounts" would mark a leaver as done while
their account stayed active, so it is transient.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import dataclass
from types import TracebackType
from typing import Any

import httpx

from core.provisioning import PatchOperation

USER_SCHEMA = "urn:ietf:params:scim:schemas:core:2.0:User"
PATCH_SCHEMA = "urn:ietf:params:scim:api:messages:2.0:PatchOp"
_PAGE_SIZE = 200
_TRANSIENT_STATUSES = frozenset({401, 403, 404, 408, 429, 500, 502, 503, 504})


class ScimError(Exception):
    """A SCIM request failed."""

    def __init__(self, message: str, status: int | None = None) -> None:
        """Describe the failure; ``status`` is the HTTP status if there was a response."""
        super().__init__(message)
        self.status = status


class ScimTransientError(ScimError):
    """A failure that may succeed if retried."""


class ScimPermanentError(ScimError):
    """A failure that retrying the same request cannot fix."""


class ScimConflictError(ScimPermanentError):
    """The app already has a user with this userName or externalId."""


@dataclass(frozen=True)
class ScimUser:
    """The parts of a SCIM User the hub uses."""

    id: str
    user_name: str
    external_id: str | None
    active: bool
    roles: frozenset[str]

    @classmethod
    def from_resource(cls, resource: Any) -> ScimUser:
        """Read a SCIM User resource.

        Raises:
            ScimTransientError: If the body is not a SCIM User, for example an
                error page from a gateway in front of the app.
        """
        try:
            return cls(
                id=str(resource["id"]),
                user_name=str(resource["userName"]),
                external_id=resource.get("externalId"),
                active=bool(resource.get("active", True)),
                roles=frozenset(
                    str(r["value"]) for r in resource.get("roles") or [] if "value" in r
                ),
            )
        except (KeyError, TypeError, AttributeError) as error:
            raise ScimTransientError(f"response is not a SCIM User: {error!r}") from error


def _filter_value(value: str) -> str:
    return value.replace("\\", "\\\\").replace('"', '\\"')


class ScimClient:
    """Calls one app's SCIM endpoint."""

    def __init__(
        self,
        base_url: str,
        token: str | None,
        timeout_seconds: float = 10.0,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        """Talk to the SCIM endpoint at ``base_url``, for example ``http://host/scim/v2``.

        Args:
            base_url: The app's SCIM base URL.
            token: Bearer token for the Authorization header.
            timeout_seconds: Timeout for each request.
            transport: Replaces the network in tests.
        """
        headers = {"Accept": "application/scim+json"}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        self._http = httpx.Client(
            base_url=base_url.rstrip("/"),
            headers=headers,
            timeout=timeout_seconds,
            transport=transport,
        )

    def __enter__(self) -> ScimClient:
        """Use the client as a context manager so connections are closed."""
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        """Close the HTTP connections."""
        self._http.close()

    def _request(
        self, method: str, path: str, correlation_id: str | None, **kwargs: Any
    ) -> httpx.Response:
        headers = {"X-Correlation-ID": correlation_id} if correlation_id else {}
        if "json" in kwargs:
            headers["Content-Type"] = "application/scim+json"
            kwargs["content"] = json.dumps(kwargs.pop("json")).encode("utf-8")
        try:
            response = self._http.request(method, path, headers=headers, **kwargs)
        except httpx.TransportError as error:
            raise ScimTransientError(f"{method} {path}: {type(error).__name__}: {error}") from error
        if response.is_success or (response.status_code == 404 and path.startswith("/Users/")):
            return response
        detail = _error_detail(response)
        message = f"{method} {path}: HTTP {response.status_code}: {detail}"
        if response.status_code in _TRANSIENT_STATUSES:
            raise ScimTransientError(message, response.status_code)
        if response.status_code == 409:
            raise ScimConflictError(message, response.status_code)
        raise ScimPermanentError(message, response.status_code)

    def _find(self, attribute: str, value: str, correlation_id: str | None) -> ScimUser | None:
        response = self._request(
            "GET",
            "/Users",
            correlation_id,
            params={"filter": f'{attribute} eq "{_filter_value(value)}"'},
        )
        resources = _list_response(response)[1]
        return ScimUser.from_resource(resources[0]) if resources else None

    def find_by_external_id(
        self, external_id: str, correlation_id: str | None = None
    ) -> ScimUser | None:
        """The user whose externalId is ``external_id``, or None."""
        return self._find("externalId", external_id, correlation_id)

    def find_by_user_name(
        self, user_name: str, correlation_id: str | None = None
    ) -> ScimUser | None:
        """The user whose userName is ``user_name`` (case-insensitive), or None."""
        return self._find("userName", user_name, correlation_id)

    def create_user(
        self,
        *,
        external_id: str,
        user_name: str,
        given_name: str,
        family_name: str,
        email: str,
        roles: Sequence[str],
        correlation_id: str | None = None,
    ) -> ScimUser:
        """Create an active user with these roles."""
        body = {
            "schemas": [USER_SCHEMA],
            "externalId": external_id,
            "userName": user_name,
            "name": {"givenName": given_name, "familyName": family_name},
            "displayName": f"{given_name} {family_name}",
            "emails": [{"value": email, "type": "work", "primary": True}],
            "active": True,
            "roles": [{"value": role} for role in roles],
        }
        response = self._request("POST", "/Users", correlation_id, json=body)
        return ScimUser.from_resource(_json_body(response))

    def patch_user(
        self, user_id: str, operations: Sequence[PatchOperation], correlation_id: str | None = None
    ) -> ScimUser:
        """Apply PATCH operations to a user.

        Raises:
            ScimPermanentError: If the user no longer exists (404) or the app refuses.
        """
        body = {"schemas": [PATCH_SCHEMA], "Operations": [op.to_scim() for op in operations]}
        response = self._request("PATCH", f"/Users/{user_id}", correlation_id, json=body)
        if response.status_code == 404:
            raise ScimPermanentError(f"PATCH /Users/{user_id}: user not found", 404)
        return ScimUser.from_resource(_json_body(response))

    def list_users(self, correlation_id: str | None = None) -> list[ScimUser]:
        """Every user in the app, reading all pages."""
        users: list[ScimUser] = []
        start = 1
        while True:
            response = self._request(
                "GET", "/Users", correlation_id, params={"startIndex": start, "count": _PAGE_SIZE}
            )
            total, resources = _list_response(response)
            users.extend(ScimUser.from_resource(r) for r in resources)
            if not resources or len(users) >= total:
                return users
            start += len(resources)


def _json_body(response: httpx.Response) -> Any:
    try:
        return response.json()
    except ValueError as error:
        raise ScimTransientError(f"response is not JSON: {response.text[:200]!r}") from error


def _list_response(response: httpx.Response) -> tuple[int, list[Any]]:
    """The totalResults and Resources of a SCIM ListResponse.

    Raises:
        ScimTransientError: If the body is not a ListResponse, so that a page from
            something other than the app is never read as "no users".
    """
    body = _json_body(response)
    if not isinstance(body, dict) or "totalResults" not in body:
        raise ScimTransientError(f"response is not a SCIM ListResponse: {str(body)[:200]}")
    resources = body.get("Resources") or []
    if not isinstance(resources, list):
        raise ScimTransientError("ListResponse Resources is not a list")
    try:
        return int(body["totalResults"]), resources
    except (TypeError, ValueError) as error:
        raise ScimTransientError(f"ListResponse totalResults is not a number: {error}") from error


def _error_detail(response: httpx.Response) -> str:
    try:
        body = response.json()
    except ValueError:
        return response.text[:300]
    if isinstance(body, dict):
        return str(body.get("detail") or body)[:300]
    return str(body)[:300]
