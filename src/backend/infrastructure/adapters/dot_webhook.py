"""Send a bounded Standard Webhooks request to a verified public HTTPS callback."""

import asyncio
from contextlib import suppress
from datetime import UTC, datetime
from http.client import HTTPSConnection
from ipaddress import ip_address, ip_network
import json
import socket
import ssl
from threading import Timer
from time import monotonic
from urllib.parse import urlsplit

from src.backend.domain.errors import messages as error_messages

_TIMEOUT = 8
_MAX_EVENT = 256 * 1024
_MAX_CHALLENGE = 4096


def _destination(url: str):
    """Require HTTPS, an ordinary DNS name and the default TLS port."""
    if (not isinstance(url, str) or not url.isascii() or len(url) > 2048
            or any(ord(c) <= 32 or ord(c) == 127 for c in url) or "\\" in url):
        raise ValueError(error_messages.INVALID_CALLBACK_URL)
    parts = urlsplit(url)
    host = parts.hostname
    if (parts.scheme != "https" or not host or not host.isascii() or "." not in host
            or parts.port not in (None, 443) or parts.username is not None or parts.fragment
            or any(not (c.isalnum() or c in ".-") for c in host)
            or not parts.path.startswith("/")):
        raise ValueError(error_messages.INVALID_CALLBACK_URL)
    try:
        ip_address(host)
    except ValueError:
        return host, parts.path + ("?" + parts.query if parts.query else "")
    raise ValueError(error_messages.CALLBACK_REQUIRES_A_DNS_NAME)


def _public_address(records):
    """Reject any nonpublic answer and select one exact numeric socket address."""
    if not records:
        raise ValueError(error_messages.CALLBACK_ADDRESS_UNAVAILABLE)
    for family, _, _, _, address in records:
        ip = ip_address(address[0])
        if (family not in (socket.AF_INET, socket.AF_INET6) or not ip.is_global
                or ip.is_multicast or ip.is_reserved or ip.is_link_local
                or (ip.version == 6 and (ip.ipv4_mapped or ip.sixtofour or ip.teredo
                                         or address[3] or ip in _NAT64))):
            raise ValueError(error_messages.CALLBACK_DNS_RETURNED_AN_UNSUPPORTED_ADDRESS)
    return records[0][0], records[0][4]


# Python treats the well-known NAT64 prefix as global even for embedded private IPv4.
_NAT64 = ip_network("64:ff9b::/96")


class _PinnedHTTPS(HTTPSConnection):
    """Connect only to the vetted sockaddr, authenticating the original DNS name."""

    def __init__(self, host, family, address, deadline):
        """Keep a single finite deadline across TLS and callback I/O."""
        super().__init__(host, 443, context=ssl.create_default_context())
        self.family, self.address, self.deadline = family, address, deadline
        self._wire = None

    def remaining(self):
        """Refuse work past the callback or subscription deadline."""
        remaining = self.deadline - monotonic()
        if remaining <= 0:
            raise TimeoutError(error_messages.CALLBACK_DEADLINE_ELAPSED)
        return remaining

    def connect(self):
        """Avoid a second resolver lookup, proxies and certificate overrides."""
        with socket.socket(self.family, socket.SOCK_STREAM) as sock:
            sock.settimeout(self.remaining())
            sock.connect(self.address)
            sock.settimeout(self.remaining())
            self.sock = self._context.wrap_socket(sock, server_hostname=self.host)
            self._wire = self.sock

    def interrupt(self):
        """Break a slow response that keeps an individual socket read active."""
        wire = self._wire
        if wire is not None:
            with suppress(OSError):
                wire.shutdown(socket.SHUT_RDWR)

    def send(self, data):
        """Check the deadline after TLS, before sending any request bytes."""
        if self.sock is None:
            self.connect()
        self.sock.settimeout(self.remaining())
        super().send(data)


def _post(host, path, family, address, deadline, body, headers, read_challenge):
    """Send once; never follow redirects or read an event delivery body."""
    conn = _PinnedHTTPS(host, family, address, deadline)
    cutoff = Timer(conn.remaining(), conn.interrupt)
    cutoff.daemon = True
    cutoff.start()
    try:
        conn.request("POST", path, body=body, headers=headers)
        conn.sock.settimeout(conn.remaining())
        with conn.getresponse() as response:
            if not 200 <= response.status < 300:
                raise ValueError(error_messages.CALLBACK_DID_NOT_ACCEPT_REQUEST)
            if not read_challenge:
                return None
            data = bytearray()
            while len(data) <= _MAX_CHALLENGE:
                conn.remaining()
                block = response.read1(_MAX_CHALLENGE + 1 - len(data))
                if not block:
                    return json.loads(data)
                data.extend(block)
            raise ValueError(error_messages.CALLBACK_CHALLENGE_RESPONSE_EXCEEDS_LIMIT)
    finally:
        cutoff.cancel()
        conn.close()


async def post_signed(url, secret, subscription_id, event_id, payload, *, expires=None, verification=False):
    """Resolve, validate and pin DNS for each signed POST with a finite wait."""
    from standardwebhooks import Webhook

    host, path = _destination(url)
    body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode()
    if len(body) > _MAX_EVENT:
        raise ValueError(error_messages.CALLBACK_REQUEST_EXCEEDS_LIMIT)
    stamp = datetime.now(UTC)
    deadline = monotonic() + _TIMEOUT
    if expires is not None:
        deadline = min(deadline, monotonic() + (expires - stamp).total_seconds())
    async with asyncio.timeout(max(0, deadline - monotonic())):
        loop = asyncio.get_running_loop()
        records = await loop.getaddrinfo(host, 443, type=socket.SOCK_STREAM, proto=socket.IPPROTO_TCP)
        family, address = _public_address(records)
        headers = {
            "Content-Type": "application/json", "webhook-id": event_id,
            "webhook-timestamp": str(int(stamp.timestamp())), "X-MCP-Subscription-Id": subscription_id,
            "webhook-signature": Webhook(secret).sign(event_id, stamp, body),
        }
        return await asyncio.to_thread(_post, host, path, family, address, deadline, body, headers, verification)
