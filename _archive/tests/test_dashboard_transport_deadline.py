"""Use deterministic injected I/O stages, never networking or traffic reproduction."""

import socket
from threading import Event

import pytest

from lighthouse.adapters.github import dashboard_deadline as deadline
from lighthouse.adapters.github import transport
from lighthouse.adapters.github.dashboard_reads import DashboardScope, ReadAction
from lighthouse.adapters.github.transport import Held


class Edges:
    """One inert connection with explicit phase, cancel and closure witnesses."""

    def __init__(self, phase: str) -> None:
        self.phase = phase
        self.tick = 0.0
        self.entered = Event()
        self.release = Event()
        self.exited = Event()
        self.closed = Event()
        self.actions: list[str] = []
        self.observed_wait: list[float] = []
        self.socket = self.Wire(self)
        self.complete = False

    def step(self, name):
        self.actions.append(name)
        if self.phase == name:
            # Model abstract progress plus an outstanding platform call, not network traffic.
            self.actions.append("progress")
            self.entered.set()
            assert self.release.wait(2)
            self.exited.set()

    def wait(self, completed, timeout):
        self.observed_wait.append(timeout)
        if self.phase == "none":
            return completed.wait(2)
        assert self.entered.wait(2)
        self.tick += timeout
        assert not completed.is_set()
        return False

    def resolve(self, *args, **kwargs):
        self.step("dns")
        return [(socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", ("192.0.2.1", 443))]

    class Wire:
        def __init__(self, outer) -> None:
            self.outer = outer

        def settimeout(self, limit):
            assert 0 < limit <= 3.0

        def connect(self, address):
            self.outer.step("tcp")

        def do_handshake(self):
            self.outer.step("tls")

        def shutdown(self, how):
            assert how == socket.SHUT_RDWR
            self.outer.actions.append("cancel-owned-socket")
            self.outer.release.set()

        def close(self):
            self.outer.closed.set()

    def wrap_socket(self, raw, **kwargs):
        assert raw is self.socket and kwargs == {"server_hostname": "api.github.com", "do_handshake_on_connect": False}
        return raw

    def request(self, connection, method, target, *, headers):
        assert connection.sock is self.socket and method == "GET"
        assert target == "/repos/example/fixture" and "Authorization" in headers
        self.step("send")

    def response(self, connection):
        self.step("headers")
        return self

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.actions.append("close-response")

    def read1(self, bound):
        assert 0 < bound <= 65536
        self.step("framing")
        self.complete = True
        return b"{}"

    def isclosed(self):
        return self.complete

    def getheaders(self):
        self.actions.append("header-evidence")
        return []

    status = 200


def inject(monkeypatch, effects):
    lane = deadline.DeadlineLane(clock=lambda: effects.tick, wait=effects.wait)
    monkeypatch.setattr(transport, "DASHBOARD_LANE", lane)
    monkeypatch.setattr(deadline.socket, "getaddrinfo", effects.resolve)
    monkeypatch.setattr(deadline.socket, "socket", lambda *args: effects.socket)
    monkeypatch.setattr(deadline.ssl, "create_default_context", lambda: effects)
    monkeypatch.setattr(transport.DashboardHTTPSConnection, "request", lambda conn, *a, **kw: effects.request(conn, *a, **kw))
    monkeypatch.setattr(transport.DashboardHTTPSConnection, "getresponse", lambda conn: effects.response(conn))
    scope = DashboardScope("example/fixture", "development")
    client = transport.HTTPSGet(scope, "inert-fixture-token")
    return lane, scope, client


@pytest.mark.parametrize("phase", ["tcp", "tls", "send", "headers", "framing"])
def test_absolute_deadline_cancels_exact_owned_block_and_discards_late_data(monkeypatch, phase) -> None:
    edges = Edges(phase)
    _, scope, client = inject(monkeypatch, edges)
    action = ReadAction(scope, client, clock=lambda: edges.tick)
    edges.tick = 9.25
    with pytest.raises(Held, match="provider-unavailable"):
        action.detail("")
    assert edges.observed_wait == [0.75]
    assert edges.actions.count("cancel-owned-socket") == 1
    assert edges.exited.wait(2) and edges.closed.wait(2)
    assert action.requests == 1 and action.bytes == 0
    if phase == "headers":
        assert "header-evidence" not in edges.actions
    if phase in {"tcp", "tls"}:
        assert "send" not in edges.actions
    if phase in {"headers", "framing"}:
        assert "close-response" in edges.actions


def test_blocked_dns_holds_one_lane_and_never_opens_a_late_socket(monkeypatch) -> None:
    edges = Edges("dns")
    lane, scope, client = inject(monkeypatch, edges)
    action = ReadAction(scope, client, clock=lambda: edges.tick)
    try:
        with pytest.raises(Held, match="provider-unavailable"):
            action.detail("")
        assert edges.observed_wait == [3.0] and not edges.exited.is_set()
        with pytest.raises(TimeoutError, match="still closing"):
            client.get("https://api.github.com/repos/example/fixture", etag=None, timeout=3, max_bytes=10)
        assert edges.actions == ["dns", "progress"]
    finally:
        edges.release.set()
    assert edges.exited.wait(2) and lane._slot.acquire(timeout=2)
    lane._slot.release()
    assert "tcp" not in edges.actions and "send" not in edges.actions


def test_success_keeps_the_same_bounded_exchange_and_closes_the_owned_connection(monkeypatch) -> None:
    effects = Edges("none")
    _, _, client = inject(monkeypatch, effects)
    answer = client.get("https://api.github.com/repos/example/fixture", etag=None, timeout=3, max_bytes=10)
    assert answer.complete and answer.body == b"{}" and answer.status == 200
    assert effects.closed.is_set()
    assert effects.actions == ["dns", "tcp", "tls", "send", "headers", "header-evidence", "framing", "close-response"]
