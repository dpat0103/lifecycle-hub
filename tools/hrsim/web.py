"""A small web page for the simulated HR system, served on localhost.

It does what the command line does (hire, transfer, terminate, rehire, leave,
drop a nightly file) with buttons, so an end-to-end test can be driven from a
browser. It is a developer tool: it listens on 127.0.0.1 only and has no login.

Every write is a POST with a JSON body. A browser only sends that cross-site
after a CORS preflight, which this server never approves, so another website
open in the same browser cannot change HR data through it.
"""

from __future__ import annotations

import json
import logging
import os
import re
import threading
from dataclasses import asdict
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import unquote

from hrsim.actions import HrActions
from hrsim.nightly_file import BAD_ROW_KINDS

_STATIC = Path(__file__).parent / "web"
_CONTENT_TYPES = {".html": "text/html", ".css": "text/css", ".js": "text/javascript"}
_WORKER_ACTION = re.compile(r"^/api/workers/([A-Za-z0-9]{1,20})/(transfer|terminate|rehire|leave)$")
_DIRECTORY_ACTION = re.compile(r"^/api/directory/([^/]{1,256})/enabled$")
_MAX_BODY = 64 * 1024
_LOGGER = logging.getLogger("hrsim.web")


class ClientError(Exception):
    """A request the page should not have sent; answered with 400."""


def make_handler(actions: HrActions) -> type[BaseHTTPRequestHandler]:
    """A request handler class bound to these HR actions."""
    # The server answers each request on its own thread, but the HR actions
    # read then write (the next worker number, the directory file), so changes
    # are made one at a time.
    write_lock = threading.Lock()

    class Handler(BaseHTTPRequestHandler):
        server_version = "hrsim"

        def log_message(self, format: str, *args: Any) -> None:
            _LOGGER.info("%s %s", self.address_string(), format % args)

        def do_GET(self) -> None:  # noqa: N802 - http.server naming
            path = self.path.split("?", 1)[0]
            try:
                self._get(path)
            except Exception:
                # Say what failed (usually the HR database), rather than dropping
                # the connection, which the page would show as "not running".
                _LOGGER.exception("request %s failed", path)
                self._error(
                    HTTPStatus.INTERNAL_SERVER_ERROR,
                    "reading HR failed; is the database running? See the hrsim log",
                )

        def _get(self, path: str) -> None:
            if path in ("/", "/index.html"):
                self._file("index.html")
            elif path.startswith("/static/"):
                self._file(path.removeprefix("/static/"))
            elif path == "/api/workers":
                self._json([w.as_json() for w in actions.database.list_workers()])
            elif path == "/api/reference":
                departments, jobs = actions.database.reference_data()
                self._json(
                    {"departments": departments, "jobs": jobs, "bad_row_kinds": list(BAD_ROW_KINDS)}
                )
            elif path == "/api/directory":
                users = sorted(
                    actions.directory.load().values(), key=lambda u: u.user_principal_name
                )
                self._json([asdict(u) for u in users])
            elif path == "/api/links":
                hub = os.environ.get("HUB_BASE_URL", "http://localhost:7071")
                app = os.environ.get("APP_BASE_URL", "http://localhost:5281")
                self._json({"hub_console": f"{hub}/console/", "app_admin": f"{app}/admin"})
            elif path == "/health":
                self._json({"status": "ok"})
            else:
                self._error(HTTPStatus.NOT_FOUND, "not found")

        def do_POST(self) -> None:  # noqa: N802 - http.server naming
            path = self.path.split("?", 1)[0]
            try:
                body = self._body()
                with write_lock:
                    result = self._post(path, body)
                self._json(result)
            except ClientError as error:
                self._error(HTTPStatus.BAD_REQUEST, str(error))
            except LookupError as error:
                self._error(HTTPStatus.NOT_FOUND, str(error))
            except ValueError as error:
                self._error(HTTPStatus.CONFLICT, str(error))
            except Exception:
                _LOGGER.exception("request %s failed", path)
                self._error(
                    HTTPStatus.INTERNAL_SERVER_ERROR, "the action failed; see the hrsim log"
                )

        def _post(self, path: str, body: dict[str, Any]) -> Any:
            if path == "/api/hire":
                worker = actions.hire(
                    _required(body, "department"),
                    _required(body, "job"),
                    _optional(body, "first_name"),
                    _optional(body, "last_name"),
                    _optional(body, "manager"),
                    bool(body.get("directory_account", True)),
                )
                return asdict(worker)
            if path == "/api/drop-file":
                bad_rows = body.get("bad_rows") or []
                if not isinstance(bad_rows, list) or any(k not in BAD_ROW_KINDS for k in bad_rows):
                    raise ClientError(f"bad_rows must be a list of: {', '.join(BAD_ROW_KINDS)}")
                name, text = actions.drop_nightly_file([str(k) for k in bad_rows])
                return {"blob": name, "rows": text.count("\n") - 1}
            if match := _WORKER_ACTION.match(path):
                worker_id, action = match.group(1).upper(), match.group(2)
                if action == "transfer":
                    return asdict(
                        actions.transfer(
                            worker_id, _required(body, "department"), _optional(body, "job")
                        )
                    )
                if action == "terminate":
                    return asdict(actions.terminate(worker_id))
                if action == "rehire":
                    return asdict(
                        actions.rehire(
                            worker_id, _optional(body, "department"), _optional(body, "job")
                        )
                    )
                return asdict(
                    actions.set_leave(worker_id, on_leave=bool(body.get("on_leave", True)))
                )
            if match := _DIRECTORY_ACTION.match(path):
                # The page percent-encodes the address (@ becomes %40).
                upn = unquote(match.group(1)).lower()
                if not actions.directory.set_enabled(upn, bool(body.get("enabled"))):
                    raise LookupError(f"no directory account {upn}")
                return {"user_principal_name": upn, "account_enabled": bool(body.get("enabled"))}
            raise LookupError("not found")

        def _body(self) -> dict[str, Any]:
            if self.headers.get("Content-Type", "").split(";")[0].strip() != "application/json":
                raise ClientError("send a JSON body with Content-Type: application/json")
            length = int(self.headers.get("Content-Length") or 0)
            if length > _MAX_BODY:
                raise ClientError("the body is too large")
            try:
                body = json.loads(self.rfile.read(length) or b"{}")
            except ValueError as error:
                raise ClientError(f"the body is not JSON: {error}") from error
            if not isinstance(body, dict):
                raise ClientError("the body must be a JSON object")
            return body

        def _file(self, name: str) -> None:
            target = (_STATIC / name).resolve()
            if _STATIC.resolve() not in target.parents or not target.is_file():
                self._error(HTTPStatus.NOT_FOUND, "not found")
                return
            content = target.read_bytes()
            self.send_response(HTTPStatus.OK)
            self.send_header(
                "Content-Type",
                _CONTENT_TYPES.get(target.suffix, "application/octet-stream") + "; charset=utf-8",
            )
            self.send_header("Content-Length", str(len(content)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(content)

        def _json(self, value: Any, status: HTTPStatus = HTTPStatus.OK) -> None:
            content = json.dumps(value, default=str).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(content)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(content)

        def _error(self, status: HTTPStatus, message: str) -> None:
            self._json({"error": message}, status)

    return Handler


def _required(body: dict[str, Any], key: str) -> str:
    value = _optional(body, key)
    if value is None:
        raise ClientError(f"{key} is required")
    return value


def _optional(body: dict[str, Any], key: str) -> str | None:
    value = body.get(key)
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    if not isinstance(value, str) or len(value) > 200:
        raise ClientError(f"{key} must be text of at most 200 characters")
    return value.strip()


def serve(actions: HrActions, port: int) -> None:
    """Serve the page on 127.0.0.1 until interrupted."""
    server = ThreadingHTTPServer(("127.0.0.1", port), make_handler(actions))
    _LOGGER.info("HR simulator on http://localhost:%d", port)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
