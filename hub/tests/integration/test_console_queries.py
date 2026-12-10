"""The operator console's read-only views, against the hub_test database."""

from __future__ import annotations

import pytest

from hrsim.actions import HrActions
from hrsim.nightly_file import build_nightly_file
from lifecycle import console_queries
from tests.integration.conftest import Harness

pytestmark = pytest.mark.integration


def test_views_follow_a_joiner_mover_and_drift(harness: Harness, hr: HrActions) -> None:
    harness.ingest.run_database()
    harness.deliver_all()
    worker = next(w for w in hr.database.list_workers() if w.employment_status == "active")
    hr.transfer(worker.worker_id, "FIN", "IC2")
    harness.ingest.run_database()
    harness.deliver_all()
    user = harness.app.by_external_id(worker.worker_id)
    assert user is not None
    user.roles.add("tickets.admin")
    harness.reconciler.run("manual")

    connection = harness.connect()
    try:
        overview = console_queries.overview(connection)
        assert overview["events_by_type"]["mover"] == 1
        assert overview["operations_by_status"].get("failed", 0) == 0
        assert overview["unpublished_events"] == 0
        assert overview["last_batch"]["status"] == "succeeded"
        assert overview["last_reconciliation"]["status"] == "succeeded"

        listed = console_queries.people(connection, worker.last_name)
        assert worker.worker_id in {p["hr_worker_id"] for p in listed}

        person = console_queries.person_detail(connection, worker.worker_id.lower())
        assert person is not None
        assert person["department"] == "FIN"
        assert [e["event_type"] for e in person["events"]] == ["mover", "joiner"]
        assert all(o["status"] == "succeeded" for o in person["operations"])
        assert person["accounts"][0]["is_active"] is True
        assert person["accounts"][0]["last_seen_at"].endswith("Z")
        assert "tickets.admin" not in person["accounts"][0]["roles"]
        assert person["findings"][0]["finding_type"] == "role_drift"
        assert person["findings"][0]["resolution"] == "auto_remediated"
        assert len(person["history"]) >= 2

        mover = person["events"][0]
        assert mover["operations"][0]["status"] == "succeeded"
        assert mover["detected_at"].endswith("Z")
        trace = console_queries.trace(connection, mover["correlation_id"].upper())
        assert trace["correlation_id"] == mover["correlation_id"]
        assert {e["action"] for e in trace["timeline"]} >= {"mover", "provisioned"}
        assert len(trace["operations"]) == 1

        assert all(f["resolution"] == "open" for f in console_queries.findings(connection, "open"))
        assert console_queries.runs(connection)[0]["role_drift_count"] == 1
        assert console_queries.operations(connection, "succeeded", limit=5)
        assert console_queries.batches(connection)
        assert console_queries.rules(connection)
        assert console_queries.apps(connection)[0]["name"]
        assert console_queries.person_detail(connection, "W999999") is None
        assert console_queries.trace(connection, "not-a-guid")["timeline"] == []
    finally:
        connection.close()


def test_rejections_view_shows_quarantined_rows(harness: Harness, hr: HrActions) -> None:
    rows = [w.as_file_row() for w in hr.database.list_workers()]
    text = build_nightly_file(rows, ["unknown_department"])
    harness.ingest.run_file("nightly.csv", text.encode("utf-8"))
    connection = harness.connect()
    try:
        rejections = console_queries.rejections(connection)
        assert len(rejections) == 1
        assert "department" in rejections[0]["reason"]
        assert (rejections[0]["source"], rejections[0]["source_name"]) == ("hr_file", "nightly.csv")
    finally:
        connection.close()
