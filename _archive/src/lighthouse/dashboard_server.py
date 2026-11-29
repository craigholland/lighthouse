"""Foreground loopback HTTP adapter over the existing public dashboard query."""

import json
import os
import re
from collections.abc import Callable
from dataclasses import asdict
from datetime import UTC, datetime
from enum import Enum
from http.server import BaseHTTPRequestHandler, HTTPServer
from importlib.resources import files
from pathlib import Path
from secrets import token_hex
from socket import socket
from typing import Protocol, cast

from lighthouse.adapters.dashboard_remote import DashboardRemote
from lighthouse.adapters.dashboard_selection import DashboardReading, load_selection
from lighthouse.adapters.github.dashboard_inventory import DashboardGitHub
from lighthouse.adapters.github.transport import Held

HOST = "127.0.0.1"
_REQUEST_HEADER = "X-Lighthouse-Dashboard"
_ASSETS = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/dashboard.css": ("dashboard.css", "text/css; charset=utf-8"),
    "/dashboard.js": ("dashboard.js", "text/javascript; charset=utf-8"),
}
_PROJECT = re.compile(r"/api/projects/([a-z0-9][a-z0-9-]{0,63})(/github(?:/(issues|pulls)/([1-9][0-9]{0,18}))?)?")


class ProjectSource(Protocol):
    @property
    def key(self) -> str: ...
    def observe(self, now: datetime) -> DashboardReading: ...


def _json_field(value: object) -> object:
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, Enum):
        return value.value
    raise TypeError("Unsupported public dashboard field.")


class DashboardServer(HTTPServer):
    """One foreground request lane: no background polling or parallel refreshes."""

    def __init__(
        self, projects: tuple[ProjectSource, ...], port: int = 0,
        *, clock: Callable[[], datetime] = lambda: datetime.now(UTC), github: DashboardGitHub | None = None,
    ) -> None:
        if type(port) is not int or not 0 <= port <= 65535:
            raise ValueError("Invalid dashboard port.")
        self.projects = {item.key: item for item in projects}
        self.clock = clock
        self.remote = DashboardRemote(github if github is not None else DashboardGitHub(os.environ.get))
        self._bindings: dict[str, tuple[str, str]] = {}
        super().__init__((HOST, port), DashboardHandler)

    def display_binding(self, project: str, fingerprint: str | None) -> str | None:
        """Issue an opaque display generation, keeping private bindings in memory."""
        if fingerprint is None:
            return None
        prior = self._bindings.get(project)
        if prior is None or prior[0] != fingerprint:
            prior = fingerprint, token_hex(16)
            self._bindings[project] = prior
        return prior[1]

    @property
    def authority(self) -> str:
        return f"{HOST}:{self.server_port}"

    def server_bind(self) -> None:
        # Avoid HTTPServer's reverse DNS lookup. This server needs no provider I/O.
        self.socket.bind(self.server_address)
        self.server_address = self.socket.getsockname()
        self.server_name = HOST
        self.server_port = self.server_address[1]

    def get_request(self) -> tuple[socket, tuple[str, int]]:
        connection, peer = super().get_request()
        connection.settimeout(2)
        return connection, peer

    def handle_error(self, request: object, client_address: object) -> None:
        """Do not emit tracebacks or local source details."""


class DashboardHandler(BaseHTTPRequestHandler):
    """Serve a fixed asset table and two narrow, read-only API resources."""

    server_version = "Lighthouse"
    sys_version = ""

    def log_message(self, format: str, *args: object) -> None:
        """Never log untrusted paths, request headers or private values."""

    def send_error(self, code: int, message: str | None = None, explain: str | None = None) -> None:
        self._reply(405 if code == 501 else code, b'{"error":"dashboard-request-unavailable"}',
                    "application/json; charset=utf-8")

    def _reply(self, code: int, data: bytes, mime: str) -> None:
        self.close_connection = True
        self.send_response(code)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "close")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'none'; style-src 'self'; script-src 'self'; connect-src 'self'; "
            "base-uri 'none'; frame-ancestors 'none'; form-action 'none'",
        )
        if code == 405:
            self.send_header("Allow", "GET")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def _json(self, response: object) -> None:
        body = json.dumps(response, default=_json_field, ensure_ascii=True, separators=(",", ":")).encode("ascii")
        self._reply(200, body, "application/json; charset=utf-8")

    def do_GET(self) -> None:
        server = cast(DashboardServer, self.server)
        origin = self.headers.get_all("Origin")
        if (self.headers.get_all("Host") != [server.authority]
                or origin is not None and origin != ["http://" + server.authority]
                or self.headers.get_all("Content-Length") not in (None, ["0"])
                or self.headers.get_all("Transfer-Encoding") is not None
                or len(self.requestline) > 2048 or self.requestline.split()[1] != self.path
                or sum(len(key) + len(value) for key, value in self.headers.items()) > 8192):
            self.send_error(400)
            return
        if asset := _ASSETS.get(self.path):
            name, mime = asset
            try:
                data = files("lighthouse").joinpath("dashboard_assets", name).read_bytes()
            except OSError:
                self.send_error(503)
                return
            self._reply(200, data, mime)
            return
        matched = _PROJECT.fullmatch(self.path)
        if self.path != "/api/projects" and (not matched or matched[1] not in server.projects):
            self.send_error(404)
            return
        if self.headers.get_all(_REQUEST_HEADER) != ["1"]:
            self.send_error(403)
            return
        if self.path == "/api/projects":
            self._json({"projects": list(server.projects)})
            return
        assert matched
        try:
            key = matched[1]
            selected = server.projects[key].observe(server.clock())
            view = asdict(selected.view)
            view["display_binding"] = server.display_binding(key, selected.fingerprint)
            if matched[3]:
                numeric = int(matched[4])
                try:
                    view["inspection"] = asdict(server.remote.inspect(key, selected, matched[3], numeric, server.clock))
                except Held:
                    view["inspection"] = None
                    view["inspection_error"] = "resource-unavailable"
                view["console"] = asdict(server.remote.projection(key, selected, server.clock()))
                return self._json(view)
            if matched[2]:
                view["github"] = asdict(server.remote.inventory(key, selected, server.clock))
            view["console"] = asdict(server.remote.projection(key, selected, server.clock()))
        except Held:
            self.send_error(409)
            return
        except Exception:
            self.send_error(503)
            return
        self._json(view)


def run_dashboard(settings: Path, port: int = 0) -> None:
    """Serve until Ctrl+C; close the socket deterministically on exit."""
    with DashboardServer(load_selection(settings), port) as server:
        print(f"Lighthouse dashboard: http://{server.authority}/ (Ctrl+C to stop)", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            print("Lighthouse dashboard stopped.", flush=True)
