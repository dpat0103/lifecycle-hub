"""The HR simulator web page's API, against the hr_test database."""

from __future__ import annotations

import os
import threading
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.parse import quote

import httpx
import pytest

from hrsim.actions import HrActions
from hrsim.directory import FakeDirectoryFile
from hrsim.hr_database import HrDatabase
from hrsim.web import make_handler

pytestmark = pytest.mark.integration


@pytest.fixture
def client(tmp_path: Path) -> Iterator[httpx.Client]:
    connection_string = os.environ.get("TEST_HR_SQL_CONNECTION")
    if not connection_string:
        pytest.skip("TEST_HR_SQL_CONNECTION is not set; run scripts/test-integration.ps1")
    actions = HrActions(HrDatabase(connection_string), FakeDirectoryFile(tmp_path / "dir.json"))
    actions.seed(5, seed=2)
    server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(actions))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        with httpx.Client(base_url=f"http://127.0.0.1:{server.server_address[1]}") as http:
            yield http
    finally:
        server.shutdown()
        server.server_close()


def test_page_and_assets_are_served(client: httpx.Client) -> None:
    assert "HR simulator" in client.get("/").text
    for asset in ("lifecycle.css", "lifecycle.js", "hrsim.js"):
        assert client.get(f"/static/{asset}").status_code == 200
    assert client.get("/static/../web.py").status_code == 404


def test_hire_transfer_terminate_and_rehire(client: httpx.Client) -> None:
    hired = client.post("/api/hire", json={"department": "ENG", "job": "IC1"}).json()
    worker_id = hired["worker_id"]
    moved = client.post(f"/api/workers/{worker_id}/transfer", json={"department": "FIN"}).json()
    assert (moved["department"], moved["version"]) == ("FIN", 2)
    gone = client.post(f"/api/workers/{worker_id}/terminate", json={}).json()
    assert gone["employment_status"] == "terminated"
    back = client.post(f"/api/workers/{worker_id}/rehire", json={}).json()
    assert back["employment_status"] == "active"
    listed = {w["worker_id"]: w for w in client.get("/api/workers").json()}
    assert listed[worker_id]["version"] == 4


def test_writes_need_a_json_body(client: httpx.Client) -> None:
    # A form post is what another website could send cross-site; it is refused.
    response = client.post("/api/hire", data={"department": "ENG", "job": "IC1"})
    assert response.status_code == 400


def test_errors_are_reported(client: httpx.Client) -> None:
    assert client.post("/api/workers/W999999/terminate", json={}).status_code == 404
    worker_id = client.get("/api/workers").json()[0]["worker_id"]
    client.post(f"/api/workers/{worker_id}/terminate", json={})
    assert client.post(f"/api/workers/{worker_id}/leave", json={}).status_code == 409
    assert client.post("/api/hire", json={"job": "IC1"}).status_code == 400
    bad = client.post("/api/drop-file", json={"bad_rows": ["nonsense"]})
    assert bad.status_code == 400


def test_directory_accounts_can_be_disabled(client: httpx.Client) -> None:
    account = client.get("/api/directory").json()[0]
    upn = account["user_principal_name"]
    # The page percent-encodes the address, as encodeURIComponent does.
    encoded = quote(upn, safe="")
    assert "%40" in encoded
    assert (
        client.post(f"/api/directory/{encoded}/enabled", json={"enabled": False}).status_code == 200
    )
    after = {a["user_principal_name"]: a for a in client.get("/api/directory").json()}
    assert after[upn]["account_enabled"] is False
    assert client.post(f"/api/directory/{upn}/enabled", json={"enabled": True}).status_code == 200
    after = {a["user_principal_name"]: a for a in client.get("/api/directory").json()}
    assert after[upn]["account_enabled"] is True


def test_concurrent_hires_get_distinct_worker_ids(client: httpx.Client) -> None:
    def hire(_: int) -> str:
        response = client.post("/api/hire", json={"department": "ENG", "job": "IC1"})
        assert response.status_code == 200, response.text
        return str(response.json()["worker_id"])

    with ThreadPoolExecutor(max_workers=6) as pool:
        ids = list(pool.map(hire, range(6)))
    assert len(set(ids)) == 6
