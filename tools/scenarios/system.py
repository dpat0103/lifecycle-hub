"""The running local system, as the scenarios see it.

Scenarios treat the system as a black box: they act through the same HTTP
APIs the web pages use (the HR simulator, the hub's operator endpoints and
the app's development admin API) and check outcomes through the hub's
read-only console views. Nothing here touches a database directly, so a
passing scenario shows the real components working together.
"""

from __future__ import annotations

import os
import subprocess
import tempfile
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx

from core.roles import RoleMappingRule, desired_roles

_ROOT = Path(__file__).resolve().parents[2]


class ScenarioError(AssertionError):
    """A scenario's expected outcome did not happen."""


def check(condition: object, message: str) -> None:
    """Fail the scenario with ``message`` unless ``condition`` holds."""
    if not condition:
        raise ScenarioError(message)


def require[T](value: T | None, message: str) -> T:
    """Return ``value``, failing the scenario with ``message`` if it is None."""
    if value is None:
        raise ScenarioError(message)
    return value


@dataclass
class System:
    """Clients for the HR simulator, the hub and the Downstream App."""

    hrsim_url: str = field(
        default_factory=lambda: os.environ.get("HRSIM_BASE_URL", "http://localhost:7080")
    )
    hub_url: str = field(
        default_factory=lambda: os.environ.get("HUB_BASE_URL", "http://localhost:7071")
    )
    app_url: str = field(
        default_factory=lambda: os.environ.get("APP_BASE_URL", "http://localhost:5281")
    )
    log: Callable[[str], None] = print
    # Workers already changed in this run, so two scenarios never share one.
    used: set[str] = field(default_factory=set)

    def __post_init__(self) -> None:  # noqa: D105
        self._http = httpx.Client(timeout=30)
        # The role mapping rules, read once: scenarios never change them.
        self._rules: list[dict[str, Any]] | None = None

    def close(self) -> None:
        """Close the HTTP connections."""
        self._http.close()

    # --- HTTP ------------------------------------------------------------------

    def _request(self, method: str, url: str, body: Any = None) -> httpx.Response:
        """Send a request; a transport failure fails the scenario, not the whole run."""
        # Every write is JSON, even an empty one: the hub and the HR simulator
        # refuse other content types so that other websites cannot post to them.
        payload = body if body is not None or method == "GET" else {}
        try:
            return self._http.request(method, url, json=payload)
        except httpx.HTTPError as error:
            raise ScenarioError(
                f"{method} {url} failed: {type(error).__name__}: {error}"
            ) from error

    def _call(self, method: str, url: str, body: Any = None, ok: tuple[int, ...] = (200,)) -> Any:
        response = self._request(method, url, body)
        if response.status_code not in ok:
            raise ScenarioError(
                f"{method} {url} returned {response.status_code}: {response.text[:300]}"
            )
        try:
            return response.json() if response.content else None
        except ValueError as error:
            raise ScenarioError(f"{method} {url} did not return JSON") from error

    def hr(self, method: str, path: str, body: Any = None) -> Any:
        """Call the HR simulator's API."""
        return self._call(method, f"{self.hrsim_url}{path}", body)

    def hub(self, method: str, path: str, body: Any = None, ok: tuple[int, ...] = (200,)) -> Any:
        """Call one of the hub's endpoints."""
        return self._call(method, f"{self.hub_url}{path}", body, ok)

    def admin(self, method: str, path: str, body: Any = None) -> Any:
        """Call the Downstream App's development admin API."""
        return self._call(method, f"{self.app_url}/admin/api{path}", body)

    def require_running(self) -> None:
        """Fail fast, with a hint, if a component is not answering."""
        for name, url in (
            ("HR simulator", f"{self.hrsim_url}/health"),
            ("hub", f"{self.hub_url}/api/health"),
            ("Downstream App", f"{self.app_url}/health"),
        ):
            try:
                healthy = self._http.get(url, timeout=5).status_code == 200
            except httpx.HTTPError:
                healthy = False
            if not healthy:
                raise ScenarioError(
                    f"the {name} is not answering at {url}; run pwsh scripts/start-all.ps1"
                )

    # --- Waiting -----------------------------------------------------------------

    def wait_for[T](
        self, what: str, probe: Callable[[], T | None], timeout: float = 60, every: float = 1.5
    ) -> T:
        """Poll ``probe`` until it returns something other than None or False."""
        self.log(f"    waiting for {what}")
        deadline = time.monotonic() + timeout
        while True:
            value = probe()
            if value is not None and value is not False:
                return value
            if time.monotonic() > deadline:
                raise ScenarioError(f"timed out after {timeout:.0f}s waiting for {what}")
            time.sleep(every)

    # --- Hub views -----------------------------------------------------------------

    def ingest_now(self) -> None:
        """Ask the hub to read HR now instead of waiting for its timer."""
        self.hub("POST", "/api/ingest/run")

    def settle(self) -> None:
        """Wait until the hub has taken in HR and applied everything it published.

        After a reset the hub knows nobody until its first ingest, and scenarios
        pick existing workers from the hub, so they start from a caught-up hub.
        """
        self.ingest_now()

        def caught_up() -> bool:
            overview = self.hub("GET", "/api/console/overview")
            return bool(
                sum(overview["people_by_status"].values()) > 0
                and overview["unpublished_events"] == 0
                and overview["operations_by_status"].get("pending", 0) == 0
            )

        self.wait_for("the hub to catch up with HR", caught_up, timeout=180, every=3)

    def reconcile(self) -> dict[str, Any]:
        """Run reconciliation, waiting if a timer run holds the lock."""

        def attempt() -> dict[str, Any] | None:
            response = self._request("POST", f"{self.hub_url}/api/reconciliation/run")
            if response.status_code == 409:  # a timer run holds the lock
                return None
            if response.status_code != 200:
                raise ScenarioError(
                    f"reconciliation returned {response.status_code}: {response.text[:300]}"
                )
            result: dict[str, Any] = response.json()
            return result

        return self.wait_for("a reconciliation run", attempt, timeout=90, every=3)

    def person(self, worker_id: str) -> dict[str, Any] | None:
        """Everything the hub knows about one worker, or None."""
        person: dict[str, Any] | None = self._call(
            "GET", f"{self.hub_url}/api/console/people/{worker_id}", ok=(200, 404)
        )
        return None if person is None or "error" in person else person

    def account(self, person: dict[str, Any], app: str = "downstream-app") -> dict[str, Any] | None:
        """The worker's account in one app, as the hub last saw it."""
        return next((a for a in person["accounts"] if a["app"] == app), None)

    def event_operations(
        self, worker_id: str, event_type: str
    ) -> tuple[dict[str, Any], list[dict[str, Any]]] | None:
        """The newest event of this type for a worker, and its operations."""
        person = self.person(worker_id)
        if person is None:
            return None
        event = next((e for e in person["events"] if e["event_type"] == event_type), None)
        if event is None:
            return None
        ops = [o for o in person["operations"] if o["idempotency_key"] == event["idempotency_key"]]
        return event, ops

    def wait_for_event_outcome(
        self, worker_id: str, event_type: str, timeout: float = 60
    ) -> dict[str, Any]:
        """Wait until a worker's newest event of this type succeeded in every app."""

        def done() -> dict[str, Any] | None:
            found = self.event_operations(worker_id, event_type)
            if found is None:
                return None
            event, ops = found
            failed = [o for o in ops if o["status"] in ("failed", "dead_lettered")]
            check(
                not failed,
                f"{event['idempotency_key']} failed: {failed and failed[0]['last_error']}",
            )
            return event if ops and all(o["status"] == "succeeded" for o in ops) else None

        return self.wait_for(f"the {event_type} event of {worker_id} to be applied", done, timeout)

    def expected_roles(
        self, department: str, job_code: str, app: str = "downstream-app"
    ) -> list[str]:
        """The roles the hub's rules map to, computed independently of the hub."""
        if self._rules is None:
            self._rules = list(self.hub("GET", "/api/console/rules"))
        rules = [
            RoleMappingRule(
                app_id=0, app_role=r["app_role"], department=r["department"],
                job_code=r["job_code"], priority=r["priority"], is_active=r["is_active"],
            )
            for r in self._rules
            if r["app"] == app
        ]  # fmt: skip
        return sorted(desired_roles(rules, 0, department, job_code))

    def pick_worker(
        self, predicate: Callable[[dict[str, Any]], bool] = lambda _: True
    ) -> dict[str, Any]:
        """An active, provisioned worker no other scenario in this run has used."""
        for person in self.hub("GET", "/api/console/people"):
            accounts = person["accounts"] or []
            if (
                person["status"] == "active"
                and person["hr_worker_id"] not in self.used
                and any(a["is_active"] for a in accounts)
                and predicate(person)
            ):
                self.used.add(person["hr_worker_id"])
                return dict(person)
        raise ScenarioError(
            "no suitable active worker is left; "
            "start over with pwsh scripts/run-scenarios.ps1 -Reset"
        )

    def loses_a_role(self, person: dict[str, Any], department: str, job_code: str) -> bool:
        """Whether moving this person to the department and job removes a role."""
        before = set(self.expected_roles(person["department"], person["job_code"]))
        return bool(before - set(self.expected_roles(department, job_code)))

    def app_is_down(self) -> bool:
        """Whether the Downstream App has stopped answering its health check."""
        try:
            return self._http.get(f"{self.app_url}/health", timeout=3).status_code != 200
        except httpx.HTTPError:
            return True

    def app_user(self, user_name: str) -> dict[str, Any]:
        """The app's own record of one user, read through its admin API."""
        users = self.admin("GET", f"/users?q={user_name}")
        match = [u for u in users if u["userName"] == user_name]
        check(match, f"the app has no user {user_name}")
        return dict(match[0])

    def run_script(self, name: str, *args: str) -> None:
        """Run one of the repo's PowerShell scripts, for example to stop the app."""
        self.log(f"    running scripts/{name} {' '.join(args)}".rstrip())
        # Output goes to a file, never a pipe: start scripts leave a component
        # running that inherits the handle, and reading a pipe would then wait
        # for that component to exit.
        with tempfile.TemporaryFile(mode="w+", encoding="utf-8", errors="replace") as output:
            completed = subprocess.run(
                ["pwsh", "-NoProfile", "-File", str(_ROOT / "scripts" / name), *args],
                stdout=output, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                timeout=600, check=False,
            )  # fmt: skip
            if completed.returncode != 0:
                output.seek(0)
                raise ScenarioError(f"scripts/{name} failed: {output.read()[-500:]}")


def utc_now() -> str:
    """Now as an ISO 8601 UTC timestamp."""
    return datetime.now(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")
