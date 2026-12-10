"""Reads an app's audit API: who held a role at a point in time.

The answer comes from the app's own temporal history (ADR 0004), so it shows
what the app actually allowed, including changes the hub did not make. The hub
adds what it knows about each holder from HR, which the app does not have.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

import httpx
import pyodbc

from lifecycle.hub_store import AppRow


class AppAuditError(Exception):
    """The app's audit API could not answer."""


def audit_base_url(app: AppRow) -> str:
    """The app's base URL, derived from its SCIM base URL.

    Every app the hub provisions serves SCIM at ``<base>/scim/v2``; the audit API
    sits next to it at ``<base>/api/audit``.
    """
    # TODO(owner): store an audit URL per app if a future app serves it elsewhere.
    url = app.scim_base_url.rstrip("/")
    suffix = "/scim/v2"
    return url[: -len(suffix)] if url.lower().endswith(suffix) else url


def role_holders(
    app: AppRow,
    token: str | None,
    role: str,
    as_of: datetime | None,
    include_inactive: bool = False,
    timeout_seconds: float = 10.0,
    transport: httpx.BaseTransport | None = None,
) -> dict[str, Any]:
    """The app's answer to "who held ``role`` at ``as_of``".

    Raises:
        AppAuditError: If the app could not be reached or refused the query.
    """
    params: dict[str, str] = {"role": role}
    if as_of is not None:
        params["asOf"] = as_of.isoformat()
    if include_inactive:
        params["includeInactive"] = "true"
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    try:
        with httpx.Client(timeout=timeout_seconds, transport=transport) as client:
            response = client.get(
                f"{audit_base_url(app)}/api/audit/role-holders", params=params, headers=headers
            )
    except httpx.TransportError as error:
        raise AppAuditError(f"{app.name}: {type(error).__name__}: {error}") from error
    if not response.is_success:
        raise AppAuditError(f"{app.name}: HTTP {response.status_code}: {response.text[:300]}")
    try:
        body = response.json()
    except ValueError as error:
        raise AppAuditError(f"{app.name}: response is not JSON") from error
    if not isinstance(body, dict) or not isinstance(body.get("holders"), list):
        raise AppAuditError(f"{app.name}: response is not a role-holders answer")
    return body


def with_hr_details(
    connection: pyodbc.Connection, holders: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """Add the hub's HR facts (name, department, job, status) to each holder.

    Holders are matched by externalId, the HR worker ID the hub sent. A holder
    the hub does not know (an account created outside the hub) gets ``person: None``.
    """
    rows = connection.execute(
        "SELECT hr_worker_id, given_name, family_name, department, job_code, status FROM dbo.person"
    ).fetchall()
    people = {
        r.hr_worker_id: {
            "hr_worker_id": r.hr_worker_id,
            "name": f"{r.given_name} {r.family_name}",
            "department": r.department,
            "job_code": r.job_code,
            "status": r.status,
        }
        for r in rows
    }
    return [
        holder | {"person": people.get(str(holder.get("externalId") or "").upper())}
        for holder in holders
    ]
