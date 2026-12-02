"""Select fixed local CNG/Schannel custody and an independent DPAPI journal channel."""

import asyncio
from base64 import b64decode, b64encode
from hashlib import sha256
from hmac import compare_digest
from pathlib import Path

from src.backend.domain.errors.runtime_client import (
    RuntimeClientProtocolError, RuntimeJournalHeldError, RuntimeTransportUnconfirmedError,
)
from src.backend.domain.errors.runtime_proof import RuntimeProofError
from src.backend.infrastructure.adapters.runtime_signatures import fixed_https_origin, load_runtime_public_key
from src.backend.infrastructure.adapters.windows.runtime_helper import WindowsRuntimeHelper
from src.backend.services.contracts.runtime_client import PreparedRuntimeRequest, RuntimePublicKey, RuntimeTransportResponse


def _decode(value: object, *, maximum: int) -> bytes:
    """Decode one canonical bounded base64 IPC string."""
    if not isinstance(value, str) or len(value) > (maximum + 2) // 3 * 4:
        raise ValueError("Invalid native field")
    raw = b64decode(value, validate=True)
    if len(raw) > maximum or b64encode(raw).decode("ascii") != value:
        raise ValueError("Invalid native field")
    return raw


class WindowsMachineChannel:
    """Implement signing and sending on one selected local Windows helper."""

    def __init__(self, helper: WindowsRuntimeHelper, origin: str, spki_digest: str) -> None:
        """Keep immutable public connection context and the already-owned child."""
        self._helper, self._origin, self._spki_digest = helper, origin, spki_digest

    @classmethod
    async def open(
        cls, powershell: Path, *, origin: str, loopback: bool, key_name: str, runtime_digest: str,
        machine_digest: str, server_ca_der: bytes, deadline: float,
    ) -> WindowsMachineChannel:
        """Open only the exact configured private key handle and public trust anchors."""
        origin = fixed_https_origin(origin)
        helper = await WindowsRuntimeHelper.open(powershell, {
            "channel": "wire", "origin": origin, "loopback": loopback, "key_name": key_name,
            "runtime_digest": runtime_digest, "machine_digest": machine_digest,
            "server_ca_der": b64encode(server_ca_der).decode("ascii"),
        }, deadline=deadline)
        return cls(helper, origin, runtime_digest)

    async def public_key(self, *, deadline: float) -> RuntimePublicKey:
        """Return only pinned, canonical public P-256 material."""
        response = await self._helper.exchange({"action": "public_key"}, deadline=deadline)
        try:
            if set(response) != {"spki"}:
                raise ValueError
            spki = _decode(response["spki"], maximum=91)
            load_runtime_public_key(spki)
            digest = sha256(spki).hexdigest()
            if not compare_digest(digest, self._spki_digest):
                raise ValueError
            return RuntimePublicKey(spki, digest)
        except (ValueError, RuntimeProofError):
            raise RuntimeClientProtocolError("Invalid native public key") from None

    async def sign(self, signature_base: bytes, *, deadline: float) -> bytes:
        """Return the native IEEE P1363 signature without access to private material."""
        if type(signature_base) is not bytes or not 1 <= len(signature_base) <= 8192:
            raise RuntimeClientProtocolError("Invalid native signing representation")
        response = await self._helper.exchange({
            "action": "sign", "base": b64encode(signature_base).decode("ascii"),
        }, deadline=deadline)
        try:
            if set(response) != {"signature"}:
                raise ValueError
            signature = _decode(response["signature"], maximum=64)
            if len(signature) != 64:
                raise ValueError
            return signature
        except ValueError:
            raise RuntimeClientProtocolError("Invalid native signature") from None

    async def send(self, request: PreparedRuntimeRequest, *, deadline: float) -> RuntimeTransportResponse:
        """Send the prepared bytes through the fixed origin without repeating a mutation."""
        if request.method != "POST" or not request.target.startswith(self._origin + "/"):
            raise RuntimeClientProtocolError("Invalid fixed-origin request")
        path = request.target[len(self._origin):]
        names = [name.lower() for name, _ in request.headers]
        if len(names) != len(set(names)):
            raise RuntimeClientProtocolError("Invalid repeated Runtime request header")
        remaining = deadline - asyncio.get_running_loop().time()
        if remaining <= 0:
            raise RuntimeTransportUnconfirmedError("Runtime request deadline elapsed")
        response = await self._helper.exchange({
            "action": "send", "path": path, "body": b64encode(request.body).decode("ascii"),
            "headers": dict(request.headers), "timeout_ms": min(10000, max(1, int(remaining * 1000))),
        }, deadline=deadline)
        try:
            if set(response) != {"status", "body"} or type(response["status"]) is not int:
                raise ValueError
            status = response["status"]
            if not 100 <= status <= 599:
                raise ValueError
            return RuntimeTransportResponse(status, _decode(response["body"], maximum=32 * 1024))
        except ValueError:
            raise RuntimeTransportUnconfirmedError("Malformed Runtime response") from None

    async def close(self, *, deadline: float) -> None:
        """Close the owned transport/custody child, not the Agent host."""
        await self._helper.close(deadline=deadline)


class WindowsJournalChannel:
    """Keep one native protected byte storage channel; the typed codec is separate."""

    def __init__(self, helper: WindowsRuntimeHelper) -> None:
        """Retain already acquired exclusive journal ownership."""
        self._helper = helper

    @classmethod
    async def open(
        cls, powershell: Path, *, root: Path, entropy: bytes, deadline: float,
    ) -> WindowsJournalChannel:
        """Open one explicit root with its binding-specific DPAPI entropy."""
        if not root.is_absolute() or type(entropy) is not bytes or len(entropy) != 32:
            raise RuntimeJournalHeldError("Invalid protected journal binding")
        helper = await WindowsRuntimeHelper.open(powershell, {
            "channel": "journal", "root": str(root), "binding_entropy": b64encode(entropy).decode("ascii"),
        }, deadline=deadline)
        return cls(helper)

    async def load_bytes(self, *, deadline: float) -> bytes | None:
        """Read or confirm absence, never falling back after any ambiguous result."""
        response = await self._helper.exchange({"action": "journal_read"}, deadline=deadline)
        try:
            if set(response) != {"journal"}:
                raise ValueError
            value = response["journal"]
            return None if value is None else _decode(value, maximum=96 * 1024)
        except ValueError:
            raise RuntimeJournalHeldError("Malformed protected journal frame") from None

    async def replace_bytes(self, value: bytes, *, expected: int | None, deadline: float) -> None:
        """Atomically verify revision, protect, replace, and read back in the native helper."""
        if type(value) is not bytes or not 1 <= len(value) <= 96 * 1024:
            raise RuntimeJournalHeldError("Invalid protected journal frame")
        response = await self._helper.exchange({
            "action": "journal_replace", "expected": expected, "journal": b64encode(value).decode("ascii"),
        }, deadline=deadline)
        if set(response) != {"saved"} or response["saved"] is not True:
            raise RuntimeJournalHeldError("Protected journal replacement unconfirmed")

    async def close(self, *, deadline: float) -> None:
        """Release the exact private journal process and its lock."""
        await self._helper.close(deadline=deadline)
