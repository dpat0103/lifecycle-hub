"""HR ingest: read an HR source, detect changes, record events, publish them.

Both sources (the HR database on a timer and nightly files dropped in blob
storage) go through the same steps:

1. Validate every row. Bad rows are quarantined with a reason; good rows go on.
2. Diff the good rows against the hub's known people (ADR 0008).
3. In one transaction, store the new HR state, record a lifecycle event for each
   change, store the quarantined rows and close the batch record. Either all of
   it is stored or none of it.
4. Publish recorded events that Service Bus has not accepted yet (the outbox).
   An event is recorded before it is sent, so a crash between the two steps
   only delays it: the next run sends it.

One ingest runs at a time, under the ``hr-ingest`` application lock, because two
runs diffing against the same known state would record the same change twice.
"""

from __future__ import annotations

import json
import logging
import uuid
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from typing import Any

from core.change_detection import DetectedChange, detect_changes
from core.idempotency import idempotency_key
from core.model import KnownPerson, WorkerRecord
from core.validation import ReferenceData, RowRejection, parse_hr_file, validate_fields
from lifecycle import hub_store
from lifecycle.db import connect, held_lock
from lifecycle.events import LifecycleEventMessage
from lifecycle.hr_source import HrDatabaseReader
from lifecycle.logs import correlated
from lifecycle.publisher import EventPublisher

INGEST_LOCK = "hr-ingest"
COMPONENT = "hr-ingest"
_LOGGER = logging.getLogger("lifecycle.ingest")


@dataclass(frozen=True)
class IngestResult:
    """What one ingest run did."""

    batch_id: str | None
    source: str
    source_name: str
    status: str
    rows_read: int = 0
    rows_rejected: int = 0
    events_created: int = 0
    events_published: int = 0
    error: str | None = None
    # Whether running the same input again might succeed (a database error) or
    # not (a file that is not text).
    retryable: bool = False

    def as_dict(self) -> dict[str, Any]:
        """The result as JSON-friendly values."""
        return asdict(self)


def person_payload(record: WorkerRecord) -> dict[str, Any]:
    """A worker's HR state as carried in an event."""
    return {
        "hr_worker_id": record.worker_id,
        "given_name": record.first_name,
        "family_name": record.last_name,
        "user_principal_name": record.work_email,
        "status": record.employment_status.value,
        "department": record.department,
        "job_code": record.job_code,
        "manager_worker_id": record.manager_worker_id,
        "start_date": record.start_date.isoformat(),
        "end_date": record.end_date.isoformat() if record.end_date else None,
    }


def _previous_payload(previous: KnownPerson | None) -> dict[str, Any] | None:
    if previous is None:
        return None
    return {
        "status": previous.status.value,
        "department": previous.department,
        "job_code": previous.job_code,
        "hr_version": previous.hr_version,
    }


class HrIngestService:
    """Runs HR ingest batches and publishes the events they record."""

    def __init__(
        self,
        hub_sql_connection: str,
        hr_reader: HrDatabaseReader | None,
        publisher: EventPublisher,
        lock_timeout_ms: int = 120_000,
    ) -> None:
        """Ingest into the hub database at ``hub_sql_connection``.

        Args:
            hub_sql_connection: ODBC connection string for the hub database.
            hr_reader: Reads the HR database; needed only for ``run_database``.
            publisher: Sends events to the topic.
            lock_timeout_ms: How long to wait for another ingest to finish.
        """
        self._hub = hub_sql_connection
        self._hr = hr_reader
        self._publisher = publisher
        self._lock_timeout_ms = lock_timeout_ms

    def run_database(self) -> IngestResult:
        """Ingest the current state of the HR database.

        The database is read on every timer run, so a run that changes nothing
        and finds no new bad rows leaves no batch record behind.
        """
        if self._hr is None:
            raise RuntimeError("no HR database reader is configured")
        source, name = "hr_database", "hr.dbo.worker"
        with held_lock(self._hub, INGEST_LOCK, self._lock_timeout_ms):
            try:
                records, rejections, rows_read = _validate_database_rows(
                    self._hr.worker_rows(), self._reference_data()
                )
                result = self._record(source, name, records, rejections, rows_read, quiet=True)
            except Exception as error:
                return self._record_failure(source, name, error)
            return self._with_published(result)

    def run_file(self, name: str, content: bytes) -> IngestResult:
        """Ingest one nightly HR file.

        A file holds only the workers HR exported; a worker missing from it is
        not treated as a leaver (ADR 0008).

        Args:
            name: The file's name, recorded on the batch.
            content: The file's bytes, which must be UTF-8 text.
        """
        source = "hr_file"
        with held_lock(self._hub, INGEST_LOCK, self._lock_timeout_ms):
            try:
                text = content.decode("utf-8")
            except UnicodeDecodeError as error:
                return self._record_failure(
                    source, name, ValueError(f"not UTF-8 text: {error}"), retryable=False
                )
            try:
                parsed = parse_hr_file(text, self._reference_data())
                rows_read = len(parsed.records) + len(parsed.rejections)
                result = self._record(
                    source, name, parsed.records, parsed.rejections, rows_read, quiet=False
                )
            except Exception as error:
                return self._record_failure(source, name, error)
            return self._with_published(result)

    def _reference_data(self) -> ReferenceData:
        # Department and job codes are HR reference data, so files are checked
        # against HR's own lists, read from the HR database (ADR 0003).
        if self._hr is None:
            raise RuntimeError("no HR database reader is configured")
        return self._hr.reference_data()

    def publish_pending(self, limit: int = 100) -> int:
        """Send every recorded event Service Bus has not accepted yet. Returns how many."""
        sent = 0
        while True:
            with connect(self._hub) as connection:
                events = hub_store.unpublished_events(connection, limit)
            if not events:
                return sent
            self._publisher.publish([LifecycleEventMessage.from_event(e) for e in events])
            with connect(self._hub) as connection:
                hub_store.mark_published(connection, [e.event_id for e in events])
            for event in events:
                correlated(_LOGGER, event.correlation_id).info(
                    "published %s event %s (%s)",
                    event.event_type,
                    event.event_id,
                    event.idempotency_key,
                )
            sent += len(events)
            if len(events) < limit:
                return sent

    def _with_published(self, result: IngestResult) -> IngestResult:
        try:
            published = self.publish_pending()
        except Exception:
            # The events are safely recorded; the next run publishes them.
            _LOGGER.exception("publishing events failed; the next run will retry")
            return result
        return IngestResult(**{**result.as_dict(), "events_published": published})

    def _record(
        self,
        source: str,
        source_name: str,
        records: Sequence[WorkerRecord],
        rejections: Sequence[RowRejection],
        rows_read: int,
        quiet: bool,
    ) -> IngestResult:
        batch_id = str(uuid.uuid4())
        with connect(self._hub) as connection:
            hub_store.start_batch(connection, batch_id, source, source_name)
            changes = detect_changes(records, hub_store.load_known_people(connection))
            stored_rejections = hub_store.insert_rejections(
                connection, batch_id, rejections, skip_already_seen_from_database=quiet
            )
            events = [
                self._store_change(connection, change, source, batch_id) for change in changes
            ]
            events_created = sum(1 for e in events if e)
            if quiet and not changes and stored_rejections == 0:
                connection.rollback()
                return IngestResult(None, source, source_name, "unchanged", rows_read)
            hub_store.finish_batch(
                connection,
                batch_id,
                "succeeded",
                rows_read=rows_read,
                rows_rejected=len(rejections),
                events_created=events_created,
            )
            hub_store.add_audit(
                connection,
                component=COMPONENT,
                action="batch_completed",
                details={
                    "batch_id": batch_id,
                    "source": source,
                    "source_name": source_name,
                    "rows_read": rows_read,
                    "rows_rejected": len(rejections),
                    "changes": len(changes),
                    "events_created": events_created,
                },
            )
        _LOGGER.info(
            "ingest batch %s from %s %s: %d rows, %d rejected, %d changes, %d events",
            batch_id, source, source_name, rows_read, len(rejections), len(changes), events_created,
        )  # fmt: skip
        return IngestResult(
            batch_id,
            source,
            source_name,
            "succeeded",
            rows_read=rows_read,
            rows_rejected=len(rejections),
            events_created=events_created,
        )

    def _store_change(
        self, connection: Any, change: DetectedChange, source: str, batch_id: str
    ) -> int | None:
        record = change.record
        person_id = hub_store.upsert_person(connection, record)
        event_type = change.kind.event_type
        if event_type is None:
            return None
        correlation_id = str(uuid.uuid4())
        key = idempotency_key(record.worker_id, event_type, record.version)
        event_id = hub_store.insert_event(
            connection,
            person_id=person_id,
            event_type=event_type.value,
            source=source,
            batch_id=batch_id,
            hr_version=record.version,
            payload={
                "person": person_payload(record),
                "previous": _previous_payload(change.previous),
            },
            idempotency_key=key,
            correlation_id=correlation_id,
        )
        log = correlated(_LOGGER, correlation_id)
        if event_id is None:
            log.info("event %s was already recorded; not recording it again", key)
            return None
        hub_store.add_audit(
            connection,
            component=COMPONENT,
            action="event_detected",
            correlation_id=correlation_id,
            person_id=person_id,
            event_id=event_id,
            details={
                "event_type": event_type.value,
                "hr_version": record.version,
                "source": source,
            },
        )
        log.info(
            "detected %s for %s at version %d", event_type.value, record.worker_id, record.version
        )
        return event_id

    def _record_failure(
        self, source: str, source_name: str, error: Exception, retryable: bool = True
    ) -> IngestResult:
        _LOGGER.exception("ingest from %s %s failed", source, source_name)
        batch_id = str(uuid.uuid4())
        message = f"{type(error).__name__}: {error}"
        try:
            with connect(self._hub) as connection:
                hub_store.start_batch(connection, batch_id, source, source_name)
                hub_store.finish_batch(connection, batch_id, "failed", error=message)
        except Exception:
            _LOGGER.exception("could not record the failed batch")
            return IngestResult(
                None, source, source_name, "failed", error=message, retryable=retryable
            )
        return IngestResult(
            batch_id, source, source_name, "failed", error=message, retryable=retryable
        )


def _validate_database_rows(
    rows: Sequence[dict[str, str]], reference: ReferenceData
) -> tuple[list[WorkerRecord], list[RowRejection], int]:
    records: list[WorkerRecord] = []
    rejections: list[RowRejection] = []
    for number, fields in enumerate(rows, start=1):
        result = validate_fields(fields, reference)
        if isinstance(result, WorkerRecord):
            records.append(result)
        else:
            worker_id = fields.get("worker_id", "").strip().upper()[:100] or None
            raw = json.dumps(fields, sort_keys=True)
            rejections.append(RowRejection(number, worker_id, raw, result))
    return records, rejections, len(rows)
