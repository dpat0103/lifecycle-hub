"""App provisioner: applies one lifecycle event to every downstream app.

For each app the event gets one provisioning operation (unique per event and
app), so a redelivered message finds the operation it already has:

* Already succeeded or skipped: nothing is done again (idempotency, ADR 0007).
* Older than the last version applied for the person: skipped as stale (ADR 0006).
* Otherwise the account is read from the app, the change is planned from the
  person's HR state at the event's version, and applied.

Errors are handled by kind:

* A transient SCIM error is retried a few times within this delivery. If it
  still fails, the message is abandoned so Service Bus redelivers it later; on
  the last delivery the operation is marked dead-lettered and Service Bus moves
  the message to the dead-letter queue.
* A permanent SCIM error (the app refused the request) is recorded as failed and
  not retried, because the same request would be refused again.

Events for one person are applied one at a time, under a per-person application
lock, so a mover and a leaver for the same person can never interleave.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import pyodbc

from core.model import EmploymentStatus
from core.provisioning import (
    Action,
    ActualAccount,
    DesiredAccount,
    PatchOperation,
    desired_account,
    is_stale,
    plan_account_change,
)
from core.roles import desired_roles
from lifecycle import hub_store
from lifecycle.db import connect, held_lock, is_deadlock
from lifecycle.events import LifecycleEventMessage
from lifecycle.hub_store import AppRow, EventRow
from lifecycle.logs import CorrelatedLogger, correlated
from lifecycle.scim_client import (
    ScimClient,
    ScimPermanentError,
    ScimTransientError,
    ScimUser,
)

COMPONENT = "app-provisioner"
_DEADLOCK_ATTEMPTS = 3
_LOGGER = logging.getLogger("lifecycle.provisioner")


class ProvisioningRetryError(RuntimeError):
    """At least one app could not be reached; Service Bus should redeliver the message."""


@dataclass(frozen=True)
class AppliedChange:
    """What provisioning did to one account."""

    action: Action
    user: ScimUser | None
    granted: tuple[str, ...]
    revoked: tuple[str, ...]
    adopted: bool


ScimClientFactory = Callable[[AppRow], ScimClient]


class Provisioner:
    """Applies lifecycle events to downstream apps over SCIM."""

    def __init__(
        self,
        hub_sql_connection: str,
        client_factory: ScimClientFactory,
        max_delivery_count: int,
        retry_delays_seconds: tuple[float, ...] = (1.0, 2.0, 4.0, 8.0),
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        """Provision from the hub database at ``hub_sql_connection``.

        Args:
            hub_sql_connection: ODBC connection string for the hub database.
            client_factory: Builds a SCIM client for an app.
            max_delivery_count: The subscription's MaxDeliveryCount.
            retry_delays_seconds: Pauses between attempts within one delivery.
            sleep: Replaced in tests so retries do not wait.
        """
        self._hub = hub_sql_connection
        self._client_factory = client_factory
        self._max_delivery_count = max_delivery_count
        self._retry_delays = retry_delays_seconds
        self._sleep = sleep

    def handle(self, message: LifecycleEventMessage, delivery_count: int) -> None:
        """Apply one event to every active app.

        Raises:
            ProvisioningRetryError: If an app could not be reached and the message
                should be redelivered.
        """
        log = correlated(_LOGGER, message.correlation_id)
        with connect(self._hub) as connection:
            event = hub_store.get_event(connection, message.event_id)
            apps = hub_store.load_active_apps(connection)
        if event is None or event.idempotency_key != message.idempotency_key:
            # Nothing to apply: the message does not match a recorded event.
            log.error(
                "event %s (%s) is not recorded; ignoring", message.event_id, message.idempotency_key
            )
            with connect(self._hub) as connection:
                hub_store.add_audit(
                    connection,
                    component=COMPONENT,
                    action="unknown_event_ignored",
                    correlation_id=message.correlation_id,
                    details={
                        "event_id": message.event_id,
                        "idempotency_key": message.idempotency_key,
                    },
                )
            return

        unreachable: list[str] = []
        try:
            with held_lock(self._hub, f"person:{event.person_id}"):
                for app in apps:
                    if not self._provision_app_retrying_deadlocks(event, app, delivery_count, log):
                        unreachable.append(app.name)
        except Exception as error:
            # Anything else that escapes (a lock timeout, a database error) also
            # sends the message back to Service Bus. On the last delivery it goes
            # to the dead-letter queue, so record that here too: otherwise the
            # operations would stay "pending" with no sign of the failure.
            if delivery_count >= self._max_delivery_count:
                self._record_dead_letter(event, error, log)
            raise
        if unreachable:
            raise ProvisioningRetryError(
                f"event {event.event_id}: could not reach {', '.join(unreachable)}; "
                f"delivery {delivery_count} of {self._max_delivery_count}"
            )

    def _record_dead_letter(self, event: EventRow, error: Exception, log: CorrelatedLogger) -> None:
        message = f"{type(error).__name__}: {error}"
        try:
            with connect(self._hub) as connection:
                count = hub_store.dead_letter_pending_operations(
                    connection, event.event_id, message
                )
                hub_store.add_audit(
                    connection,
                    component=COMPONENT,
                    action="dead_lettered",
                    correlation_id=event.correlation_id,
                    person_id=event.person_id,
                    event_id=event.event_id,
                    details={"error": message, "operations": count},
                )
        except Exception:
            log.exception("could not record that event %s was dead-lettered", event.event_id)
            return
        log.error("event %s goes to the dead-letter queue: %s", event.event_id, message)

    def _provision_app_retrying_deadlocks(
        self, event: EventRow, app: AppRow, delivery_count: int, log: CorrelatedLogger
    ) -> bool:
        """Provision one app, running it again if SQL Server picks it as a deadlock victim.

        Provisioning one app is idempotent: a second run finds the operation and
        reads the account from the app again, so repeating it is safe.
        """
        for attempt in range(1, _DEADLOCK_ATTEMPTS + 1):
            try:
                return self._provision_app(event, app, delivery_count, log)
            except pyodbc.Error as error:
                if not is_deadlock(error) or attempt == _DEADLOCK_ATTEMPTS:
                    raise
                log.warning("%s: database deadlock, running again (%d)", app.name, attempt)
                self._sleep(0.25 * attempt)
        raise AssertionError("unreachable")  # pragma: no cover

    def _provision_app(
        self, event: EventRow, app: AppRow, delivery_count: int, log: CorrelatedLogger
    ) -> bool:
        """Provision one app. Returns False if it should be retried on redelivery."""
        with connect(self._hub) as connection:
            operation = hub_store.ensure_operation(connection, event, app.app_id)
            if operation.status != "pending":
                hub_store.add_audit(
                    connection,
                    component=COMPONENT,
                    action="duplicate_skipped",
                    correlation_id=event.correlation_id,
                    person_id=event.person_id,
                    app_id=app.app_id,
                    event_id=event.event_id,
                    details={"operation_id": operation.operation_id, "status": operation.status},
                )
                log.info(
                    "%s: operation %s is already %s; not applying again",
                    app.name, operation.operation_id, operation.status,
                )  # fmt: skip
                return True
            last_applied = hub_store.last_applied_version(connection, event.person_id, app.app_id)
            if is_stale(event.hr_version, last_applied):
                detail = {"reason": "stale", "last_applied_version": last_applied}
                hub_store.update_operation(
                    connection,
                    operation.operation_id,
                    status="skipped",
                    detail=detail,
                    completed=True,
                )
                self._audit(connection, event, app, "stale_skipped", detail)
                log.info(
                    "%s: version %d is older than applied version %s; skipped",
                    app.name, event.hr_version, last_applied,
                )  # fmt: skip
                return True
            rules = hub_store.load_rules(connection)

        person = event.payload["person"]
        roles = desired_roles(rules, app.app_id, person["department"], person["job_code"])
        desired = desired_account(EmploymentStatus(person["status"]), roles)
        attempts = operation.attempt_count
        for attempt, delay in enumerate((*self._retry_delays, None), start=1):
            attempts += 1
            try:
                with self._client_factory(app) as client:
                    applied = apply_desired_state(client, person, desired, event.correlation_id)
            except ScimTransientError as error:
                log.warning("%s: attempt %d failed: %s", app.name, attempt, error)
                if delay is not None:
                    with connect(self._hub) as connection:
                        hub_store.update_operation(
                            connection, operation.operation_id, status="pending",
                            attempt_count=attempts, last_error=str(error),
                        )  # fmt: skip
                    self._sleep(delay)
                    continue
                return self._give_up_for_now(
                    event, app, operation.operation_id, attempts, error, delivery_count, log
                )
            except ScimPermanentError as error:
                self._finish(
                    event, app, operation.operation_id, attempts, "failed", None, str(error)
                )
                log.error("%s: the app refused the change; not retrying: %s", app.name, error)
                return True
            self._finish(event, app, operation.operation_id, attempts, "succeeded", applied, None)
            log.info(
                "%s: %s %s (granted %s, revoked %s)",
                app.name, applied.action.value, person["hr_worker_id"],
                list(applied.granted), list(applied.revoked),
            )  # fmt: skip
            return True
        return False  # pragma: no cover - the loop always returns

    def _give_up_for_now(
        self,
        event: EventRow,
        app: AppRow,
        operation_id: int,
        attempts: int,
        error: Exception,
        delivery_count: int,
        log: CorrelatedLogger,
    ) -> bool:
        last_delivery = delivery_count >= self._max_delivery_count
        with connect(self._hub) as connection:
            hub_store.update_operation(
                connection,
                operation_id,
                status="dead_lettered" if last_delivery else "pending",
                attempt_count=attempts,
                last_error=str(error),
                completed=last_delivery,
            )
            if last_delivery:
                self._audit(
                    connection, event, app, "dead_lettered",
                    {"operation_id": operation_id, "attempts": attempts, "error": str(error)},
                )  # fmt: skip
        if last_delivery:
            log.error(
                "%s: giving up after %d attempts; the message goes to the dead-letter queue",
                app.name,
                attempts,
            )
        else:
            log.warning("%s: still unreachable; Service Bus will redeliver", app.name)
        return False

    def _finish(
        self,
        event: EventRow,
        app: AppRow,
        operation_id: int,
        attempts: int,
        status: str,
        applied: AppliedChange | None,
        error: str | None,
    ) -> None:
        detail: dict[str, Any] = {"event_type": event.event_type, "hr_version": event.hr_version}
        if applied is not None:
            detail |= {
                "granted": list(applied.granted),
                "revoked": list(applied.revoked),
                "account_id": applied.user.id if applied.user else None,
                "adopted_existing_account": applied.adopted,
            }
        with connect(self._hub) as connection:
            hub_store.update_operation(
                connection,
                operation_id,
                status=status,
                attempt_count=attempts,
                action=applied.action.value if applied else None,
                last_error=error,
                detail=detail,
                completed=True,
            )
            if applied is not None and applied.user is not None:
                hub_store.upsert_app_account(
                    connection,
                    app_id=app.app_id,
                    account_id=applied.user.id,
                    user_name=applied.user.user_name,
                    person_id=event.person_id,
                    is_active=applied.user.active,
                    roles=applied.user.roles,
                )
            action = "provisioned" if status == "succeeded" else "provisioning_failed"
            self._audit(
                connection, event, app, action, detail | ({"error": error} if error else {})
            )

    @staticmethod
    def _audit(
        connection: Any, event: EventRow, app: AppRow, action: str, details: dict[str, Any]
    ) -> None:
        hub_store.add_audit(
            connection,
            component=COMPONENT,
            action=action,
            correlation_id=event.correlation_id,
            person_id=event.person_id,
            app_id=app.app_id,
            event_id=event.event_id,
            details=details,
        )


def find_account(
    client: ScimClient, hr_worker_id: str, user_principal_name: str, correlation_id: str | None
) -> tuple[ScimUser | None, bool]:
    """The person's account in the app, and whether it was found by userName only.

    An account is matched by externalId (the HR worker ID). An account with the
    person's userName and no externalId is adopted: it was created before the hub
    managed the app. An account with the userName but another person's
    externalId belongs to someone else, and touching it would be wrong.

    Raises:
        ScimPermanentError: If the userName belongs to a different HR worker.
    """
    user = client.find_by_external_id(hr_worker_id, correlation_id)
    if user is not None:
        return user, False
    by_name = client.find_by_user_name(user_principal_name, correlation_id)
    if by_name is None:
        return None, False
    if by_name.external_id is None:
        return by_name, True
    raise ScimPermanentError(
        f"userName {user_principal_name} belongs to externalId {by_name.external_id}, "
        f"not {hr_worker_id}"
    )


def apply_desired_state(
    client: ScimClient,
    person: dict[str, Any],
    desired: DesiredAccount,
    correlation_id: str | None,
) -> AppliedChange:
    """Read the account, plan the change and apply it."""
    worker_id = str(person["hr_worker_id"])
    upn = str(person["user_principal_name"])
    user, adopted = find_account(client, worker_id, upn, correlation_id)
    actual = ActualAccount(user.id, user.active, user.roles) if user else None
    plan = plan_account_change(desired, actual)

    if plan.action is Action.CREATE:
        created = client.create_user(
            external_id=worker_id,
            user_name=upn,
            given_name=str(person["given_name"]),
            family_name=str(person["family_name"]),
            email=upn,
            roles=plan.create_roles,
            correlation_id=correlation_id,
        )
        return AppliedChange(plan.action, created, plan.granted, plan.revoked, adopted=False)

    operations = list(plan.patch_operations)
    if adopted:
        operations.insert(0, PatchOperation("replace", "externalId", worker_id))
    if user is not None and operations:
        user = client.patch_user(user.id, operations, correlation_id)
    return AppliedChange(plan.action, user, plan.granted, plan.revoked, adopted)
