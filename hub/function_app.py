"""The hub's Azure Functions: HR ingest, event consumers and operator endpoints.

Each function is a thin adapter: it reads its trigger, calls a service in
``lifecycle`` and maps the outcome to the trigger's way of succeeding or failing.
The services hold the logic, so they can be tested without the Functions host.

Locally every value comes from .env through scripts/start-hub.ps1. Function keys
are not checked by the local host; in Azure the operator endpoints need one.
"""

from __future__ import annotations

import json
import logging
import uuid
from datetime import datetime
from functools import cache
from pathlib import Path
from typing import Any

import azure.functions as func
import httpx

from lifecycle import console_queries, dead_letters, hub_store
from lifecycle.app_audit import AppAuditError, audit_base_url, role_holders, with_hr_details
from lifecycle.audit_writer import record_event
from lifecycle.db import connect
from lifecycle.directory import FakeDirectory
from lifecycle.directory_sync import link_person
from lifecycle.events import InvalidMessageError, LifecycleEventMessage, is_smoke_message
from lifecycle.hr_source import HrDatabaseReader
from lifecycle.hub_store import AppRow
from lifecycle.ingest import HrIngestService
from lifecycle.provisioner import Provisioner
from lifecycle.publisher import ServiceBusEventPublisher
from lifecycle.reconciler import Reconciler
from lifecycle.scim_client import ScimClient
from lifecycle.settings import Settings

app = func.FunctionApp(http_auth_level=func.AuthLevel.FUNCTION)
_LOGGER = logging.getLogger("lifecycle.functions")
logging.getLogger("lifecycle").setLevel(logging.INFO)


@cache
def _settings() -> Settings:
    return Settings.from_environment()


def _ingest_service() -> HrIngestService:
    settings = _settings()
    return HrIngestService(
        settings.hub_sql_connection,
        HrDatabaseReader(settings.hr_sql_connection),
        ServiceBusEventPublisher(settings.servicebus_connection, settings.lifecycle_topic),
    )


def _scim_client(target: AppRow) -> ScimClient:
    # TODO(owner): replace the dev token with an Entra token per app when Azure resumes (ADR 0011).
    settings = _settings()
    return ScimClient(target.scim_base_url, settings.scim_dev_token, settings.scim_timeout_seconds)


def _provisioner() -> Provisioner:
    settings = _settings()
    return Provisioner(
        settings.hub_sql_connection,
        _scim_client,
        settings.max_delivery_count,
        settings.retry_delays_seconds,
    )


def _reconciler() -> Reconciler:
    settings = _settings()
    directory = (
        FakeDirectory(settings.fake_directory_path) if settings.fake_directory_path else None
    )
    return Reconciler(
        settings.hub_sql_connection,
        HrDatabaseReader(settings.hr_sql_connection),
        directory,
        _scim_client,
    )


def _event_message(
    message: func.ServiceBusMessage, subscription: str
) -> LifecycleEventMessage | None:
    """The lifecycle event in a delivered message, or None for a smoke-check message.

    Raises:
        InvalidMessageError: If the message is not a lifecycle event. Raising
            sends it back, and after MaxDeliveryCount it reaches the dead-letter
            queue, where an operator can see it, instead of vanishing.
    """
    properties = getattr(message, "application_properties", None) or getattr(
        message, "user_properties", None
    )
    if is_smoke_message(properties):
        return None
    try:
        return LifecycleEventMessage.from_json(message.get_body().decode("utf-8"))
    except (InvalidMessageError, UnicodeDecodeError) as error:
        _LOGGER.error(
            "message %s on %s is not a lifecycle event: %s", message.message_id, subscription, error
        )
        if int(message.delivery_count or 1) == 1:
            try:
                with connect(_settings().hub_sql_connection) as connection:
                    hub_store.add_audit(
                        connection,
                        component=subscription,
                        action="malformed_message",
                        correlation_id=_uuid_or_none(message.correlation_id),
                        details={"message_id": message.message_id, "error": str(error)},
                    )
            except Exception:
                _LOGGER.exception("could not record the malformed message")
        raise InvalidMessageError(str(error)) from error


def _uuid_or_none(value: str | None) -> str | None:
    try:
        return str(uuid.UUID(value)) if value else None
    except ValueError:
        return None


def _json(body: Any, status_code: int = 200) -> func.HttpResponse:
    return func.HttpResponse(
        json.dumps(body, default=str), status_code=status_code, mimetype="application/json"
    )


# --- HR ingest ---------------------------------------------------------------


@app.timer_trigger(
    arg_name="timer", schedule="%HR_INGEST_SCHEDULE%", run_on_startup=False, use_monitor=False
)
def hr_ingest_timer(timer: func.TimerRequest) -> None:
    """Read the HR database and publish any changes."""
    result = _ingest_service().run_database()
    if result.status == "failed":
        _LOGGER.error("HR database ingest failed: %s", result.error)


@app.blob_trigger(
    arg_name="blob", path="%HR_DROP_CONTAINER%/{name}", connection="STORAGE_CONNECTION"
)
def hr_file_dropped(blob: func.InputStream) -> None:
    """Ingest a nightly HR file dropped in the container."""
    name = (blob.name or "unnamed").rsplit("/", 1)[-1]
    result = _ingest_service().run_file(name, blob.read())
    _LOGGER.info("HR file %s: %s", name, json.dumps(result.as_dict()))
    if result.status == "failed" and result.retryable:
        # Raising makes the host try the file again, and after five failures move
        # it to the poison queue, instead of marking it done while unprocessed.
        raise RuntimeError(f"ingesting HR file {name} failed: {result.error}")


def _cross_site_refusal(req: func.HttpRequest) -> func.HttpResponse | None:
    """Refuse an operator POST that is not marked as JSON.

    Locally the Functions host checks no keys, so any web page open in the
    browser could otherwise send these requests. A browser only sends a JSON
    content type cross-site after a CORS preflight, which the hub never
    approves, so requiring it blocks that. Scripts and the console send it.
    """
    content_type = (req.headers.get("Content-Type") or "").split(";")[0].strip().lower()
    if content_type != "application/json":
        return _json({"error": "send Content-Type: application/json"}, 415)
    return None


@app.route(route="api/ingest/run", methods=["POST"])
def ingest_now(req: func.HttpRequest) -> func.HttpResponse:
    """Run HR database ingest now instead of waiting for the timer."""
    if refusal := _cross_site_refusal(req):
        return refusal
    result = _ingest_service().run_database()
    return _json(result.as_dict(), 500 if result.status == "failed" else 200)


# --- Lifecycle event consumers -----------------------------------------------


@app.service_bus_topic_trigger(
    arg_name="message",
    topic_name="%LIFECYCLE_TOPIC%",
    subscription_name="app-provisioner",
    connection="SERVICEBUS_CONNECTION",
)
def app_provisioner(message: func.ServiceBusMessage) -> None:
    """Apply a lifecycle event to every downstream app.

    Raising abandons the message, so Service Bus redelivers it; after the
    subscription's MaxDeliveryCount it moves to the dead-letter queue.
    """
    event = _event_message(message, "app-provisioner")
    if event is not None:
        _provisioner().handle(event, int(message.delivery_count or 1))


@app.service_bus_topic_trigger(
    arg_name="message",
    topic_name="%LIFECYCLE_TOPIC%",
    subscription_name="audit-writer",
    connection="SERVICEBUS_CONNECTION",
)
def audit_writer(message: func.ServiceBusMessage) -> None:
    """Record a lifecycle event in the audit trail."""
    event = _event_message(message, "audit-writer")
    if event is not None:
        record_event(_settings().hub_sql_connection, event)


@app.service_bus_topic_trigger(
    arg_name="message",
    topic_name="%LIFECYCLE_TOPIC%",
    subscription_name="directory-sync",
    connection="SERVICEBUS_CONNECTION",
)
def directory_sync(message: func.ServiceBusMessage) -> None:
    """Link the event's person to their directory account."""
    event = _event_message(message, "directory-sync")
    settings = _settings()
    if event is not None and settings.fake_directory_path is not None:
        link_person(settings.hub_sql_connection, FakeDirectory(settings.fake_directory_path), event)


# --- Reconciliation ----------------------------------------------------------


@app.timer_trigger(
    arg_name="timer", schedule="%RECONCILIATION_SCHEDULE%", run_on_startup=False, use_monitor=False
)
def reconciliation_timer(timer: func.TimerRequest) -> None:
    """Compare every app and the directory with HR, and fix or report drift."""
    _reconciler().run("timer")


@app.route(route="api/reconciliation/run", methods=["POST"])
def reconcile_now(req: func.HttpRequest) -> func.HttpResponse:
    """Run reconciliation now instead of waiting for the timer."""
    if refusal := _cross_site_refusal(req):
        return refusal
    result = _reconciler().run("manual")
    status_code = {"failed": 500, "skipped": 409}.get(result.status, 200)
    body = result.as_dict()
    if result.status == "failed":
        body["error"] = "; ".join(result.errors) or "reconciliation failed"
    elif result.status == "skipped":
        body["error"] = "another reconciliation run is in progress"
    return _json(body, status_code)


@app.route(route="api/findings/{finding_id:int}/{action}", methods=["POST"])
def resolve_finding(req: func.HttpRequest) -> func.HttpResponse:
    """Close an open finding by hand.

    ``accept`` means the difference is known and allowed, so later runs keep the
    finding accepted instead of opening it again; ``resolve`` means it was fixed
    outside the hub. The body may carry ``{"note": "..."}``, kept with the finding.
    """
    if refusal := _cross_site_refusal(req):
        return refusal
    finding_id = int(req.route_params["finding_id"])
    resolution = {"accept": "accepted", "resolve": "manually_resolved"}.get(
        req.route_params["action"]
    )
    if resolution is None:
        return _json({"error": "use /accept or /resolve"}, 404)
    try:
        body = req.get_json() if req.get_body() else {}
    except ValueError:
        return _json({"error": "the body must be JSON"}, 400)
    note = str(body.get("note") or "") if isinstance(body, dict) else ""
    with connect(_settings().hub_sql_connection) as connection:
        if not hub_store.resolve_finding(connection, finding_id, resolution, note or None):
            return _json({"error": f"finding {finding_id} is not open"}, 409)
        hub_store.add_audit(
            connection,
            component="operator",
            action=f"finding_{resolution}",
            details={"finding_id": finding_id, "note": note},
        )
    return _json({"finding_id": finding_id, "resolution": resolution})


# --- Operator endpoints ------------------------------------------------------


@app.route(route="api/health", methods=["GET"], auth_level=func.AuthLevel.ANONYMOUS)
def health(req: func.HttpRequest) -> func.HttpResponse:
    """Whether the hub is running and can reach its database."""
    try:
        with connect(_settings().hub_sql_connection) as connection:
            connection.execute("SELECT 1").fetchone()
    except Exception as error:
        _LOGGER.exception("health check failed")
        return _json({"status": "unhealthy", "error": type(error).__name__}, 503)
    return _json({"status": "ok"})


@app.route(route="api/events/{event_id:int}/redeliver", methods=["POST"])
def redeliver_event(req: func.HttpRequest) -> func.HttpResponse:
    """Publish a recorded event again.

    Succeeded operations are never repeated, so this is safe to use to show
    idempotency. With ``?retry_failed=true`` failed and dead-lettered operations
    are made pending first, so the fixed cause can be retried.
    """
    if refusal := _cross_site_refusal(req):
        return refusal
    event_id = int(req.route_params["event_id"])
    retry_failed = req.params.get("retry_failed", "").lower() == "true"
    reset = _redeliver(event_id, retry_failed)
    if reset is None:
        return _json({"error": f"event {event_id} not found"}, 404)
    return _json({"event_id": event_id, "redelivered": True, "operations_reset": reset})


def _redeliver(event_id: int, retry_failed: bool) -> int | None:
    """Publish a recorded event again. Returns how many operations were reset, or None."""
    with connect(_settings().hub_sql_connection) as connection:
        event = hub_store.get_event(connection, event_id)
        if event is None:
            return None
        reset = hub_store.reset_operations_for_retry(connection, event_id) if retry_failed else 0
        hub_store.add_audit(
            connection,
            component="operator",
            action="event_redelivered",
            correlation_id=event.correlation_id,
            person_id=event.person_id,
            event_id=event_id,
            details={"retry_failed": retry_failed, "operations_reset": reset},
        )
    settings = _settings()
    ServiceBusEventPublisher(settings.servicebus_connection, settings.lifecycle_topic).publish(
        [LifecycleEventMessage.from_event(event)]
    )
    return reset


@app.route(route="api/reports/role-holders", methods=["GET"])
def role_holders_report(req: func.HttpRequest) -> func.HttpResponse:
    """Who held a role in each app at a point in time, from the apps' own history.

    Query: ``role`` (required), ``asOf`` (ISO 8601, default now) and
    ``includeInactive=true`` to list deactivated accounts that kept the role.
    """
    role = (req.params.get("role") or "").strip()
    if not role:
        return _json({"error": "the role query parameter is required"}, 400)
    as_of_text = req.params.get("asOf")
    try:
        as_of = datetime.fromisoformat(as_of_text) if as_of_text else None
    except ValueError:
        return _json({"error": "asOf must be an ISO 8601 date and time"}, 400)
    include_inactive = req.params.get("includeInactive", "").lower() == "true"
    settings = _settings()
    with connect(settings.hub_sql_connection) as connection:
        apps = hub_store.load_active_apps(connection)
        answers: list[dict[str, Any]] = []
        for target in apps:
            try:
                body = role_holders(
                    target, settings.scim_dev_token, role, as_of, include_inactive,
                    settings.scim_timeout_seconds,
                )  # fmt: skip
            except AppAuditError as error:
                answers.append({"app": target.name, "error": str(error), "holders": []})
                continue
            answers.append(
                {
                    "app": target.name,
                    "as_of": body.get("asOf"),
                    "count": body.get("count"),
                    "holders": with_hr_details(connection, list(body["holders"])),
                }
            )
    return _json({"role": role, "as_of": as_of_text, "apps": answers})


# --- Operator console ----------------------------------------------------------
#
# A static page (hub/console) plus read-only JSON views. Changes go through the
# operator endpoints above, which are audited. Locally the Functions host does
# not check keys; in Azure the views need a function key like every other
# operator endpoint.
# TODO(owner): decide how operators sign in to the console if Azure resumes.

_CONSOLE_DIR = Path(__file__).parent / "console"
_CONSOLE_TYPES = {".html": "text/html", ".css": "text/css", ".js": "text/javascript"}


@app.route(route="console/{*file}", methods=["GET"], auth_level=func.AuthLevel.ANONYMOUS)
def console_page(req: func.HttpRequest) -> func.HttpResponse:
    """The console's static files."""
    name = req.route_params.get("file") or "index.html"
    target = (_CONSOLE_DIR / name).resolve()
    if _CONSOLE_DIR.resolve() not in target.parents or not target.is_file():
        return func.HttpResponse("not found", status_code=404)
    return func.HttpResponse(
        target.read_bytes(),
        mimetype=_CONSOLE_TYPES.get(target.suffix, "application/octet-stream"),
        charset="utf-8",
        headers={"Cache-Control": "no-store"},
    )


def _int_param(req: func.HttpRequest, name: str) -> int | None:
    value = req.params.get(name)
    return int(value) if value and value.isdigit() else None


@app.route(route="api/console/{view}", methods=["GET"])
def console_view(req: func.HttpRequest) -> func.HttpResponse:
    """One read-only console view.

    Views: overview, people, events, operations, batches, rejections, findings,
    runs, rules, apps and dead-letters.
    """
    view = req.route_params["view"]
    settings = _settings()
    if view == "dead-letters":
        try:
            return _json(
                dead_letters.peek(settings.servicebus_connection, settings.lifecycle_topic)
            )
        except Exception as error:
            _LOGGER.exception("could not read the dead-letter queues")
            return _json({"error": f"could not read the dead-letter queues: {error}"}, 503)
    limit = _int_param(req, "limit")
    health_targets: list[AppRow] = []
    with connect(settings.hub_sql_connection) as connection:
        if view == "overview":
            body: Any = console_queries.overview(connection)
            health_targets = hub_store.load_active_apps(connection)
        elif view == "people":
            body = console_queries.people(connection, req.params.get("q"))
        elif view == "events":
            body = console_queries.events(connection, limit=limit)
        elif view == "operations":
            body = console_queries.operations(
                connection, req.params.get("status") or None, limit=limit
            )
        elif view == "batches":
            body = console_queries.batches(connection, limit)
        elif view == "rejections":
            body = console_queries.rejections(connection, limit)
        elif view == "findings":
            body = console_queries.findings(
                connection, req.params.get("resolution") or None, limit=limit
            )
        elif view == "runs":
            body = console_queries.runs(connection, limit)
        elif view == "rules":
            body = console_queries.rules(connection)
        elif view == "apps":
            body = console_queries.apps(connection)
        else:
            return _json({"error": f"unknown view {view}"}, 404)
    if view == "overview":
        # Checked after the database connection is closed: an app that hangs must
        # not hold a hub connection for the length of the timeout.
        body["app_health"] = _app_health(health_targets)
    return _json(body)


@app.route(route="api/console/people/{worker_id}", methods=["GET"])
def console_person(req: func.HttpRequest) -> func.HttpResponse:
    """Everything the hub knows about one person."""
    with connect(_settings().hub_sql_connection) as connection:
        person = console_queries.person_detail(connection, req.route_params["worker_id"])
    if person is None:
        return _json({"error": "no such person"}, 404)
    return _json(person)


@app.route(route="api/console/trace/{correlation_id}", methods=["GET"])
def console_trace(req: func.HttpRequest) -> func.HttpResponse:
    """Every record carrying one correlation ID."""
    with connect(_settings().hub_sql_connection) as connection:
        return _json(console_queries.trace(connection, req.route_params["correlation_id"]))


@app.route(route="api/dead-letters/{subscription}/{message_id}/resend", methods=["POST"])
def resend_dead_letter(req: func.HttpRequest) -> func.HttpResponse:
    """Send a dead-lettered event again and remove it from the dead-letter queue.

    For the provisioner's dead letters, failed and dead-lettered operations
    are made pending first, because the usual reason to resend is that the
    cause (an app outage) has been fixed.
    """
    if refusal := _cross_site_refusal(req):
        return refusal
    settings = _settings()

    def republish(event_id: int, retry_failed: bool) -> None:
        if _redeliver(event_id, retry_failed) is None:
            raise LookupError(f"event {event_id} is not recorded")

    try:
        found = dead_letters.resend(
            settings.servicebus_connection,
            settings.lifecycle_topic,
            req.route_params["subscription"],
            req.route_params["message_id"],
            republish,
        )
    except (ValueError, LookupError) as error:
        return _json({"error": str(error)}, 409)
    if not found:
        return _json({"error": "no such message in the dead-letter queue"}, 404)
    return _json({"resent": True, "message_id": req.route_params["message_id"]})


def _app_health(targets: list[AppRow]) -> list[dict[str, Any]]:
    """Whether each app answers its health check, for the overview."""
    results = []
    for target in targets:
        url = f"{audit_base_url(target)}/health"
        try:
            response = httpx.get(url, timeout=3)
            healthy = response.status_code == 200
            detail = f"HTTP {response.status_code}"
        except httpx.HTTPError as error:
            healthy, detail = False, type(error).__name__
        results.append({"app": target.name, "healthy": healthy, "detail": detail, "url": url})
    return results
