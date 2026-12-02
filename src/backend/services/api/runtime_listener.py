"""Supervise two Uvicorn TLS listeners without a second worker process."""

import asyncio
from collections.abc import Callable
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
import signal
import ssl
from threading import Event, Thread, current_thread, main_thread
from time import monotonic
from typing import Any

from cryptography import x509
from cryptography.hazmat.primitives.serialization import Encoding
from cryptography.x509.oid import ExtendedKeyUsageOID
from uvicorn import Config, Server


class ListenerFailure(RuntimeError):
    """The paired listener process cannot start or stop safely."""


@dataclass(frozen=True, slots=True)
class ListenerBinding:
    """Associate one explicit HTTPS socket with its isolated ASGI route set."""

    app: Any
    host: str
    port: int
    tls: ssl.SSLContext


def _server_tls(cert: Path, key: Path) -> ssl.SSLContext:
    """Load operator-provisioned server credentials with TLS 1.2 or newer."""
    if not cert.is_absolute() or not key.is_absolute():
        raise ListenerFailure("TLS paths must be absolute")
    try:
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.minimum_version = ssl.TLSVersion.TLSv1_2
        context.load_cert_chain(cert, key)
    except (OSError, ValueError):
        raise ListenerFailure("Invalid listener server credentials") from None
    return context


def owner_server_tls(cert: Path, key: Path) -> ssl.SSLContext:
    """Keep native Owner HTTPS separate from the Runtime client-certificate gate."""
    return _server_tls(cert, key)


def proxy_server_tls(cert: Path, key: Path, proxy_leaf_path: Path) -> ssl.SSLContext:
    """Trust only one current clientAuth leaf, not its issuer or ambient roots.

    Raises:
        ListenerFailure: The exact configured PEM leaf or listener credentials are invalid.
    """
    context = _server_tls(cert, key)
    try:
        if not proxy_leaf_path.is_absolute():
            raise ValueError
        with proxy_leaf_path.open("rb") as stream:
            wire = stream.read(8193)
        if not 1 <= len(wire) <= 8192:
            raise ValueError
        certificates = x509.load_pem_x509_certificates(wire)
        if len(certificates) != 1:
            raise ValueError
        leaf, = certificates
        # Load only the canonical parsed object so any noncertificate material
        # accepted beside PEM text cannot enter the verification store.
        if wire.strip() != leaf.public_bytes(Encoding.PEM).strip():
            raise ValueError
        now = datetime.now(UTC)
        basic = leaf.extensions.get_extension_for_class(x509.BasicConstraints).value
        usage = leaf.extensions.get_extension_for_class(x509.KeyUsage).value
        eku = leaf.extensions.get_extension_for_class(x509.ExtendedKeyUsage).value
        if (basic.ca or not usage.digital_signature or set(eku) != {ExtendedKeyUsageOID.CLIENT_AUTH}
                or not leaf.not_valid_before_utc <= now < leaf.not_valid_after_utc):
            raise ValueError
        context.load_verify_locations(cadata=wire.decode("ascii"))
    except (OSError, ValueError, x509.ExtensionNotFound, x509.DuplicateExtension):
        raise ListenerFailure("Invalid pinned proxy client certificate") from None
    context.verify_mode = ssl.CERT_REQUIRED
    context.verify_flags |= ssl.VERIFY_X509_PARTIAL_CHAIN | ssl.VERIFY_X509_STRICT
    return context


class _Admission:
    """Allow no business requests until both listeners are ready or during drain."""

    def __init__(self, app: Any, ready: Event, stopping: Event, failed: Event) -> None:
        """Share the pair's admission event without transferring app ownership."""
        self._app = app
        self._ready = ready
        self._stopping = stopping
        self._failed = failed

    async def __call__(self, scope: dict, receive: Callable, send: Callable) -> None:
        """Reject requests while the two-listener process is not jointly ready."""
        if self._ready.is_set() and not (self._stopping.is_set() or self._failed.is_set()):
            await self._app(scope, receive, send)
        elif scope["type"] == "http":
            await send({"type": "http.response.start", "status": 503,
                        "headers": [(b"cache-control", b"no-store")]})
            await send({"type": "http.response.body", "body": b""})
        elif scope["type"] == "websocket":
            await send({"type": "websocket.close", "code": 1013})


class ListenerPair:
    """One process controls shared startup, admission and bounded thread joins.

    The caller owns the one database and uses dispose once the listeners exit.
    ASGI lifespan is intentionally off: the two apps share that one owner.
    """

    def __init__(
        self, owner: ListenerBinding, runtime: ListenerBinding, *,
        dispose: Callable[[], None], log_level: str = "warning",
        startup_timeout: float = 8, shutdown_timeout: float = 6,
        maintenance: Callable[[], None] | None = None,
    ) -> None:
        """Capture separate route/SSL configurations without binding either socket."""
        if owner.port == runtime.port or not (0 < startup_timeout <= 30 and 3 <= shutdown_timeout <= 30):
            raise ListenerFailure("Invalid two-listener process configuration")
        self._bindings = (owner, runtime)
        self._dispose = dispose
        self._maintenance = maintenance
        self._log_level = log_level
        self._startup_timeout = startup_timeout
        self._shutdown_timeout = shutdown_timeout
        self._ready = Event()
        self._stopping = Event()
        self._used = False

    def stop(self) -> None:
        """Close admission immediately and signal one bounded shutdown."""
        self._ready.clear()
        self._stopping.set()

    @contextmanager
    def _signals(self, enabled: bool):
        """Installs and restores main-thread handlers only for the entry point."""
        if not enabled:
            yield
            return
        if current_thread() is not main_thread():
            raise ListenerFailure("Listener signal ownership requires main thread")
        previous = {}
        try:
            for sig in (signal.SIGTERM, signal.SIGINT):
                previous[sig] = signal.signal(sig, self._on_signal)
            yield
        finally:
            for sig, handler in previous.items():
                signal.signal(sig, handler)

    def _on_signal(self, _sig: int, _frame: object) -> None:
        """Request orderly stop without touching a worker or storage."""
        self.stop()

    def _make_server(self, binding: ListenerBinding, failed: Event) -> Server:
        """Configure one HTTP-only TLS worker without proxy trust or access logging."""
        config = Config(
            _Admission(binding.app, self._ready, self._stopping, failed), host=binding.host, port=binding.port,
            interface="asgi3", lifespan="off", ws="none", proxy_headers=False,
            access_log=False, workers=1, log_level=self._log_level, timeout_graceful_shutdown=2,
        )
        config.load()
        config.ssl = binding.tls
        return Server(config)

    def _run_server(self, server: Server, failed: Event) -> None:
        """Use Uvicorn's public serve API and signal failure immediately on exit."""
        try:
            asyncio.run(server.serve())
        except (Exception, SystemExit):
            failed.set()
        finally:
            if not self._stopping.is_set():
                failed.set()
                self._ready.clear()

    def _maintain(self, failed: Event) -> None:
        """Run bounded expiry-only sweeps without sharing a listener Session."""
        if self._maintenance is None:
            return
        try:
            while not (self._stopping.is_set() or failed.is_set()):
                self._maintenance()
                self._stopping.wait(10)
        except (Exception, SystemExit):
            failed.set()
            self._ready.clear()

    def run(self, *, install_signals: bool = True) -> None:
        """Serve both listeners or fail closed, with a single bounded drain.

        Raises:
            ListenerFailure: Startup, a worker or the bounded shutdown failed.
        """
        if self._used:
            raise ListenerFailure("Listener pair can run only once")
        self._used = True
        servers: list[Server] = []
        workers: list[Thread] = []
        failed = Event()
        try:
            with self._signals(install_signals):
                servers = [self._make_server(binding, failed) for binding in self._bindings]
                for name, server in zip(("owner-https", "runtime-https"), servers, strict=True):
                    thread = Thread(target=self._run_server, args=(server, failed), name=name, daemon=True)
                    thread.start()
                    workers.append(thread)
                deadline = monotonic() + self._startup_timeout
                while not self._stopping.is_set() and not all(s.started for s in servers):
                    if failed.is_set() or monotonic() >= deadline:
                        raise ListenerFailure("Listener pair could not start")
                    self._stopping.wait(.025)
                if failed.is_set():
                    raise ListenerFailure("Listener pair could not start")
                if not self._stopping.is_set():
                    self._ready.set()
                    if self._maintenance is not None:
                        thread = Thread(target=self._maintain, args=(failed,), name="runtime-retention", daemon=True)
                        thread.start()
                        workers.append(thread)
                while not self._stopping.wait(.025):
                    if failed.is_set():
                        raise ListenerFailure("Listener stopped unexpectedly")
        finally:
            self.stop()
            for server in servers:
                server.should_exit = True
            deadline = monotonic() + self._shutdown_timeout
            for thread in workers:
                thread.join(max(0, deadline - monotonic()))
            if any(thread.is_alive() for thread in workers):
                # Do not dispose storage while a worker could still be using it.
                # The entry point exits the process on this terminal failure.
                raise ListenerFailure("Listener shutdown exceeded its bound")
            self._dispose()
