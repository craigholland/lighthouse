"""D02 installed entry and guarded loopback composition on test-owned sources."""

import http.client
import json
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from threading import Thread

import pytest
from test_dashboard import NOW, config

from lighthouse.adapters.dashboard_selection import _receipt, load_selection
from lighthouse.adapters.sqlite.ledger import SQLiteLedger
from lighthouse.dashboard_server import DashboardServer

HEADER = {"X-Lighthouse-Dashboard": "1"}


def selection(tmp_path: Path) -> Path:
    packet = tmp_path / "private-dashboard-settings.toml"
    service = config().service
    profiles = {key: config(key).profile for key in ("alpha", "beta")}
    packet.write_text(
        f'version = 1\nservice = "{service.as_posix()}"\n'
        + "".join(
            f'[[projects]]\nid = "{key}"\nprofile = "{value.as_posix()}"\n'
            f'ledger = "{(tmp_path / (key + ".sqlite")).as_posix()}"\n'
            f'activation = "{(tmp_path / (key + ".json")).as_posix()}"\n'
            for key, value in profiles.items()
        ), encoding="utf-8",
    )
    return packet


@contextmanager
def running(projects, **settings):
    with DashboardServer(projects, clock=lambda: NOW, **settings) as server:
        worker = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.025}, daemon=True)
        worker.start()
        try:
            yield server
        finally:
            server.shutdown()
            worker.join(3)
            assert not worker.is_alive()


def request(server, path, *, method="GET", headers=None):
    conn = http.client.HTTPConnection(*server.server_address, timeout=4)
    try:
        conn.request(method, path, headers=headers or {})
        response = conn.getresponse()
        return response.status, dict(response.getheaders()), response.read()
    finally:
        conn.close()


def test_actual_http_selects_only_existing_sources_and_does_not_write(tmp_path: Path) -> None:
    projects = load_selection(selection(tmp_path))
    ledger = tmp_path / "alpha.sqlite"
    SQLiteLedger.initialize(ledger)
    before = ledger.read_bytes()
    (tmp_path / "alpha.json").write_text(json.dumps({
        "version": 1, "repository": "example-org/alpha", "state": "enabled-assisted",
        "profile_fingerprint": config().registration().fingerprint,
        "activated_utc": "2026-11-28 10:30:00 UTC", "private": "secret-render-sentinel",
    }), encoding="utf-8")
    with running(projects) as server:
        assert server.server_address[0] == "127.0.0.1"
        _, _, encoded = request(server, "/api/projects", headers=HEADER)
        assert json.loads(encoded) == {"projects": ["alpha", "beta"]}
        status, heads, encoded = request(server, "/api/projects/alpha", headers=HEADER)
        view = json.loads(encoded)
        assert status == 200 and heads["Cache-Control"] == "no-store"
        assert view["project"]["repository"] == "example-org/alpha" and view["activation"] == "active"
        assert view["activation_recorded_at"] == "2026-11-28T10:30:00+00:00"
        assert view["ledger"]["phase"] == "idle"
        assert view["provider"]["state"] == "unavailable" and view["observed_issue_count"] is None
        assert b"secret-render-sentinel" not in encoded and b"credential" not in encoded
        assert str(tmp_path).encode() not in encoded and b"fingerprint" not in encoded
        _, _, encoded = request(server, "/api/projects/beta", headers=HEADER)
        view = json.loads(encoded)
        assert view["ledger"] is None and view["ledger_source"]["state"] == "unavailable"
        assert view["activation"] == "unknown" and view["project"]["project"] == "beta"
        for path, mime in (("/", "text/html"), ("/dashboard.css", "text/css"), ("/dashboard.js", "text/javascript")):
            code, headers, body = request(server, path)
            assert code == 200 and headers["Content-Type"].startswith(mime) and body
            assert "Access-Control-Allow-Origin" not in headers
            assert "frame-ancestors 'none'" in headers["Content-Security-Policy"]
    assert ledger.read_bytes() == before and not (tmp_path / "beta.sqlite").exists()


@pytest.mark.parametrize(("method", "path", "headers", "expected"), [
    ("GET", "/api/projects", {}, 403),
    ("GET", "/api/projects", {**HEADER, "Host": "example.invalid"}, 400),
    ("GET", "/api/projects", {**HEADER, "Origin": "https://example.invalid"}, 400),
    ("POST", "/api/projects", HEADER, 405),
    ("OPTIONS", "/api/projects", HEADER, 405),
    ("GET", "/api/projects/another", HEADER, 404),
    ("GET", "/not-an-asset", HEADER, 404),
    ("GET", "/api/projects?select=other", HEADER, 404),
])
def test_http_contract_guards_before_source(method, path, headers, expected, capsys) -> None:
    class NeverRead:
        key = "alpha"

        def observe(self, now):
            raise AssertionError("unexpected-read-secret")

    with running((NeverRead(),)) as server:
        code, heads, body = request(server, path, method=method, headers=headers)
        assert code == expected and b"dashboard-request-unavailable" in body
        assert "Access-Control-Allow-Origin" not in heads and b"unexpected-read-secret" not in body
    assert capsys.readouterr().err == ""


def test_concurrent_http_refresh_and_private_source_error(tmp_path: Path) -> None:
    alpha = load_selection(selection(tmp_path))[0]

    class Source:
        key = "alpha"
        reads = 0

        def observe(self, now):
            self.reads += 1
            if self.reads == 2:
                raise OSError("private-error-sentinel")
            return alpha.observe(now)

    source = Source()
    with running((source,)) as server, ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(request, server, "/api/projects/alpha", headers=HEADER) for _ in range(2)]
        responses = [future.result(timeout=5) for future in futures]
        assert sorted(code for code, _, _ in responses) == [200, 503]
        assert all(b"private-error-sentinel" not in body for _, _, body in responses)
        assert source.reads == 2
    assert not (tmp_path / "alpha.sqlite").exists()


def test_installed_dashboard_help_and_invalid_selection_are_inert(tmp_path: Path) -> None:
    first = subprocess.run(
        [sys.executable, "-I", "-m", "lighthouse", "dashboard", "--help"],
        cwd=tmp_path, capture_output=True, check=True, timeout=8,
    )
    assert b"--settings" in first.stdout and not first.stderr
    result = subprocess.run(
        [sys.executable, "-I", "-m", "lighthouse", "dashboard", "--settings", "private-sentinel"],
        cwd=tmp_path, capture_output=True, check=False, timeout=8,
    )
    assert result.returncode == 2 and not result.stdout
    assert b"private-sentinel" not in result.stderr and b"Traceback" not in result.stderr


def test_split_receipt_matches_definition_and_accepts_offset(tmp_path: Path) -> None:
    from dataclasses import replace

    local = config().registration()
    identity = replace(local.identity, approved_revision="a" * 40, approved_digest="b" * 64)
    registration = replace(local, identity=identity)
    path = tmp_path / "record.json"
    data = {
        "version": 1, "repository": identity.repository, "state": "enabled-assisted",
        "profile_fingerprint": registration.fingerprint, "definition": {"commit": "a" * 40, "sha256": "b" * 64},
        "activated_utc": "2026-11-28T03:00:00-07:00",
    }
    path.write_text(json.dumps(data), encoding="utf-8")
    receipt = _receipt(path, registration)
    assert receipt and receipt.recorded_at == datetime(2026, 11, 28, 10, tzinfo=UTC)
    for field, replacement in (("definition", None), ("activated_utc", "invalid"),
                               ("profile_fingerprint", "foreign"), ("repository", "another/example")):
        path.write_text(json.dumps({**data, field: replacement}), encoding="utf-8")
        assert _receipt(path, registration) is None


def test_http_binding_generation_changes_only_after_a_new_verified_profile(tmp_path: Path) -> None:
    from dataclasses import replace

    from test_dashboard_local import recorded_fixture

    from lighthouse.domain.workflow import Outcome

    source = load_selection(selection(tmp_path))[0]
    profile = tmp_path / "selected-profile.toml"
    original = source.configuration.profile.read_text(encoding="utf-8")
    profile.write_text(original, encoding="utf-8")
    source = replace(source, configuration=replace(source.configuration, profile=profile))
    path = tmp_path / "alpha.sqlite"
    ledger = SQLiteLedger.initialize(path)
    recorded_fixture(ledger, phase=Outcome.AWAIT_OWNER)
    before = path.read_bytes()
    initial_fingerprint = source.registration().fingerprint

    with running((source,)) as server:
        def read() -> dict:
            status, _, body = request(server, "/api/projects/alpha", headers=HEADER)
            assert status == 200 and initial_fingerprint.encode() not in body
            return json.loads(body)

        first = read()
        assert first["ledger"]["phase"] == "await-owner"
        assert first["ledger_source"]["state"] == "current"
        assert first["display_binding"] and read()["display_binding"] == first["display_binding"]
        retained = path.rename(tmp_path / "owned-ledger-retained")
        missing = read()
        assert missing["ledger"] is None and missing["ledger_source"]["state"] == "unavailable"
        assert missing["display_binding"] == first["display_binding"]
        assert retained.read_bytes() == before and not path.exists()
        profile.write_text("invalid profile", encoding="utf-8")
        unverified = read()
        assert unverified["project"] is None and unverified["display_binding"] is None
        profile.write_text(original.replace("lead = 102", "lead = 402"), encoding="utf-8")
        changed = read()
        assert changed["project"]["roster"][1]["account_id"] == 402
        assert changed["display_binding"] and changed["display_binding"] != first["display_binding"]
        assert changed["ledger"] is None and changed["ledger_source"]["state"] == "unavailable"
    assert retained.read_bytes() == before and not path.exists()
