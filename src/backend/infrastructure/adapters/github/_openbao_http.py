"""Bound verified HTTPS exchanges for the GitHub-only OpenBao adapter."""

from dataclasses import dataclass, field
import http.client
import io
import json
from pathlib import Path
import socket
import ssl
import time
from urllib.parse import urlsplit

from src.backend.domain.errors.github import CredentialError

MAX_RESPONSE = 65536


def _unique_object(pairs):
    """Reject ambiguous duplicate JSON keys instead of choosing a secret value."""
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON key")
        result[key] = value
    return result


@dataclass(frozen=True, slots=True)
class _Reply:
    """Retain a bounded parsed reply without including its contents in repr."""

    status: int
    value: object = field(repr=False)


class _DeadlineReader(io.RawIOBase):
    """Apply the original exchange deadline to every buffered socket read."""

    def __init__(self, connection, deadline):
        """Keep the already verified TLS connection and monotonic deadline."""
        self.connection, self.deadline, self.received = connection, deadline, 0

    def readable(self):
        """Expose only read access to the standard HTTP response parser."""
        return True

    def readinto(self, buffer):
        """Bound slow/trickling headers, chunk framing and body by time and bytes."""
        remaining = self.deadline - time.monotonic()
        if remaining <= 0 or self.received > MAX_RESPONSE + 65536:
            raise TimeoutError
        self.connection.settimeout(remaining)
        count = self.connection.recv_into(buffer)
        self.received += count
        return count


class _ResponseSocket:
    """Supply a deadline-aware file to Python's standard HTTP parser."""

    def __init__(self, connection, deadline):
        """Wrap one TLS connection without transferring its lifetime."""
        self.connection, self.deadline = connection, deadline

    def makefile(self, mode):
        """Return a bounded binary stream for HTTPResponse."""
        if mode != "rb":
            raise ValueError
        return io.BufferedReader(_DeadlineReader(self.connection, self.deadline))


class _OpenBaoHttp:
    """Use only verified HTTPS, without redirects, retries or response logging.

    Socket and parsing work share one monotonic deadline. System DNS resolution
    precedes socket establishment and is subject to the host resolver's own bound;
    this synchronous adapter cannot forcibly cancel the operating-system resolver.
    """

    def __init__(self, address: str, ca_file: str):
        """Validate a service origin; no network or credential access occurs."""
        parsed = urlsplit(address)
        if (parsed.scheme != "https" or not parsed.hostname or parsed.username
                or parsed.password or parsed.path not in ("", "/") or parsed.query
                or parsed.fragment):
            raise ValueError("Invalid OpenBao origin")
        self.host, self.port, self.ca_file = parsed.hostname, parsed.port or 8200, ca_file

    def request(self, method: str, path: str, *, deadline: float, token: str = "", data=None) -> _Reply:
        """Exchange one bounded JSON message; errors never include body or credentials.

        Mutations are attempted once. Any transport/parse failure after sending may
        follow a committed write; caller-owned readback/compensation remains required.
        """
        connection = None
        try:
            ca_path = Path(self.ca_file)
            if not ca_path.is_file():
                raise ValueError
            with ca_path.open("rb") as stream:
                ca = stream.read(1048577)
            if len(ca) > 1048576:
                raise ValueError
            context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
            context.minimum_version = ssl.TLSVersion.TLSv1_2
            context.load_verify_locations(cadata=ca.decode("ascii"))
            body = b"" if data is None else json.dumps(data, allow_nan=False, separators=(",", ":")).encode()
            if len(body) > MAX_RESPONSE or any(c in token for c in "\r\n\x00"):
                raise ValueError
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError
            raw = socket.create_connection((self.host, self.port), timeout=remaining)
            try:
                raw.settimeout(max(0.001, deadline - time.monotonic()))
                connection = context.wrap_socket(raw, server_hostname=self.host)
            except BaseException:
                raw.close()
                raise
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError
            headers = [f"{method} /v1/{path} HTTP/1.1", f"Host: {self.host}:{self.port}", "Connection: close", "Content-Type: application/json", f"Content-Length: {len(body)}"]
            if token:
                headers.append("X-Vault-Token: " + token)
            connection.settimeout(remaining)
            connection.sendall(("\r\n".join(headers) + "\r\n\r\n").encode("ascii") + body)
            with http.client.HTTPResponse(_ResponseSocket(connection, deadline)) as response:
                response.begin()
                length = response.getheader("Content-Length")
                if length is not None and (not length.isdecimal() or int(length) > MAX_RESPONSE):
                    raise ValueError
                if length is not None and response.getheader("Transfer-Encoding") is not None:
                    raise ValueError
                payload = response.read(MAX_RESPONSE + 1)
                if (len(payload) > MAX_RESPONSE or time.monotonic() > deadline
                        or (length is not None and len(payload) != int(length))):
                    raise ValueError
                value = None if not payload else json.loads(payload, object_pairs_hook=_unique_object,
                    parse_constant=lambda value: (_ for _ in ()).throw(ValueError()))
                return _Reply(response.status, value)
        except (OSError, ValueError, TypeError, UnicodeError, http.client.HTTPException, RecursionError):
            raise CredentialError("Protected credential exchange could not be confirmed") from None
        finally:
            if connection is not None:
                connection.close()
