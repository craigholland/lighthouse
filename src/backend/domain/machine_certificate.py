"""Represent public Machine TLS enrollment and observed admission, not Agent identity."""

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from hashlib import sha256
from uuid import UUID


def issuer_serial_digest(issuer: str, serial: str) -> str:
    """Bind the canonical public issuer ID and serial without exposing the certificate."""
    return sha256(f"{issuer}:{serial}".encode("ascii")).hexdigest()


class MachineCertificateState(StrEnum):
    """Keep database authority distinct from Caddy network admission."""

    REGISTERED = "registered"
    ACTIVE = "active"
    REVOKED = "revoked"


@dataclass(frozen=True, slots=True)
class MachineLeaf:
    """Validated public TLS leaf fields, never a private key."""

    fingerprint: str
    issuer_fingerprint: str
    public_key_fingerprint: str
    serial: str
    not_before: datetime
    not_after: datetime


@dataclass(frozen=True, slots=True)
class MachineCertificate:
    """Current or historical immutable association of public leaf and Machine."""

    uid: UUID
    machine_uid: UUID
    leaf: MachineLeaf
    authority_epoch: int
    state: MachineCertificateState
    registered_at: datetime
    observed_at: datetime | None = None
    activated_at: datetime | None = None
    revoked_at: datetime | None = None
    network_revocation_observed_at: datetime | None = None
