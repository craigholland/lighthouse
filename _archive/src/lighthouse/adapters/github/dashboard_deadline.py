"""Deadline-owned HTTPS exchange for the bounded dashboard transport only."""

from __future__ import annotations

import http.client
import socket
import ssl
from collections.abc import Callable
from threading import BoundedSemaphore, Event, Lock, Thread
from time import monotonic
from typing import Protocol


class Stream(Protocol):
    def shutdown(self, how: int) -> None: ...


class Lease:
    """One deadline and a cancellation reference to an exact owned socket."""

    def __init__(self, deadline: float, clock: Callable[[], float]) -> None:
        self._deadline, self._clock = deadline, clock
        self._lock = Lock()
        self._cancelled = False
        self._stream: Stream | None = None

    def remaining(self) -> float:
        with self._lock:
            left = self._deadline - self._clock()
            if self._cancelled or left <= 0:
                raise TimeoutError("dashboard request deadline")
            return left

    def bind(self, stream: Stream) -> None:
        """Publish the one socket the watchdog may interrupt; never borrow another."""
        with self._lock:
            if self._cancelled or self._clock() >= self._deadline:
                raise TimeoutError("dashboard request deadline")
            self._stream = stream

    def cancel(self) -> None:
        """Interrupt the exact owned socket without waiting for the request worker."""
        with self._lock:
            self._cancelled = True
            stream = self._stream
        if stream is not None:
            try:
                stream.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass


class DeadlineLane:
    """At most one active/parked bounded request, including uncancellable OS DNS."""

    def __init__(
        self, *, clock: Callable[[], float] = monotonic,
        wait: Callable[[Event, float], bool] = Event.wait,
    ) -> None:
        self._clock, self._wait = clock, wait
        self._slot = BoundedSemaphore(1)

    def run[T](self, timeout: float, read: Callable[[Lease], T]) -> T:
        """Return or fail at the action limit; never accept a late worker result."""
        lease = Lease(self._clock() + timeout, self._clock)
        if not self._slot.acquire(blocking=False):
            raise TimeoutError("dashboard transport still closing")
        done = Event()
        results: list[T] = []
        errors: list[Exception] = []

        def own() -> None:
            try:
                lease.remaining()
                results.append(read(lease))
            except Exception as failure:
                errors.append(failure)
            finally:
                self._slot.release()
                done.set()

        try:
            Thread(target=own, name="lighthouse-dashboard-read", daemon=True).start()
        except BaseException:
            self._slot.release()
            raise
        try:
            if not self._wait(done, lease.remaining()):
                raise TimeoutError("dashboard request deadline")
            lease.remaining()
        except BaseException:
            lease.cancel()
            raise
        if errors:
            raise errors[0]
        if not results:
            raise OSError("dashboard transport unavailable")
        return results[0]


class DashboardHTTPSConnection(http.client.HTTPSConnection):
    """Give the deadline watchdog ownership from TCP connect through HTTP framing."""

    def __init__(self, lease: Lease) -> None:
        self._tls_context = ssl.create_default_context()
        super().__init__("api.github.com", timeout=lease.remaining(), context=self._tls_context)
        self._lease = lease

    def connect(self) -> None:
        # getaddrinfo may be uncancellable. The bounded lane parks until it
        # returns, then the deadline check prevents any subsequent socket or GET.
        self._lease.remaining()
        endpoints = socket.getaddrinfo(self.host, self.port, type=socket.SOCK_STREAM)
        self._lease.remaining()
        if not endpoints:
            raise OSError("dashboard endpoint unavailable")
        family, kind, proto, _, address = endpoints[0]
        raw = socket.socket(family, kind, proto)
        owned: socket.socket = raw
        try:
            self._lease.bind(raw)
            raw.settimeout(self._lease.remaining())
            raw.connect(address)
            raw.settimeout(self._lease.remaining())
            tls = self._tls_context.wrap_socket(raw, server_hostname=self.host, do_handshake_on_connect=False)
            owned = tls
            self._lease.bind(tls)
            tls.settimeout(self._lease.remaining())
            tls.do_handshake()
            self._lease.remaining()
            self.sock = owned
        except BaseException:
            owned.close()
            raise


DASHBOARD_LANE = DeadlineLane()
