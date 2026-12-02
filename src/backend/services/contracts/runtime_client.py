"""Declare the narrowly scoped Runtime signing and verified transport capabilities."""

from dataclasses import dataclass, field
from typing import Protocol


@dataclass(frozen=True, slots=True)
class RuntimePublicKey:
    """Return public key material only, already bound to the selected local key."""

    spki: bytes
    fingerprint: str


@dataclass(frozen=True, slots=True)
class PreparedRuntimeRequest:
    """Carry the exact request bytes and fixed target, redacting proof material."""

    method: str
    target: str
    body: bytes = field(repr=False)
    headers: tuple[tuple[str, str], ...] = field(repr=False)


@dataclass(frozen=True, slots=True)
class RuntimeTransportResponse:
    """Return bounded untrusted response data received over verified Machine TLS."""

    status: int
    body: bytes = field(repr=False)
    headers: tuple[tuple[str, str], ...] = field(default=(), repr=False)


class RuntimeSigner(Protocol):
    """Sign only prepared P-256 bytes using one operator-configured local key.

    Deadlines use the caller's monotonic clock; cancellation stops its own
    helper request. Implementations never return/export a private key, copy a
    signing base to logs, or select another key when the bound key fails.
    """

    async def public_key(self, *, deadline: float) -> RuntimePublicKey:
        """Return canonical DER P-256 SPKI and its lowercase SHA-256 digest."""
        ...

    async def sign(self, signature_base: bytes, *, deadline: float) -> bytes:
        """Return one RFC 9421 P-256 signature (64-byte IEEE P1363)."""
        ...


class RuntimeRequestEncoder(Protocol):
    """Apply the fixed RFC 9421 profile without leaking library objects."""

    async def prepare(
        self, *, path: str, body: bytes, runtime_uid: str, machine_fingerprint: str,
        key_id: str, nonce: str, issued_at: int, expires_at: int, deadline: float,
        execution_secret: bytes | None = None,
    ) -> PreparedRuntimeRequest:
        """Return the exact signed request or raise a sanitized protocol/custody failure."""
        ...


class MachineTlsTransport(Protocol):
    """Send fixed immutable requests through one explicitly configured TLS origin.

    Deadline/cancellation bounds local waiting; a lost response does not imply
    rollback. No redirection, ambient proxy, cookie auth or fallback transport.
    """

    async def send(self, request: PreparedRuntimeRequest, *, deadline: float) -> RuntimeTransportResponse:
        """Return one bounded response or raise a sanitized client transport error."""
        ...
