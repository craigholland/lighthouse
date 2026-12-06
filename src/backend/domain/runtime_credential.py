"""Separate public credential authorization from Node possession evidence."""

from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from uuid import UUID


class PossessionState(StrEnum):
    """Report evidence honestly; saving a private key never establishes PROVEN."""

    AWAITING_PROOF = "AWAITING_PROOF"
    PROVEN = "PROVEN"
    UNKNOWN = "UNKNOWN"


@dataclass(frozen=True, slots=True)
class GeneratedRuntimeKey:
    """Ephemeral key-generation result; private PEM is excluded from repr.

    This native value crosses only the injected cryptography/application
    boundary. Never persist, log or expose it to an Agent or ordinary UI result.
    """

    public_key: bytes
    private_key_pem: bytes = field(repr=False)


@dataclass(frozen=True, slots=True)
class RuntimeCredential:
    """Backend-owned public authorization record, distinct from Runtime identity.

    Attributes:
        uid: Opaque current-credential reference, replaced when the key changes.
        runtime_uid: Persistent Runtime to which the key belongs.
        public_key: Ed25519 SubjectPublicKeyInfo DER; contains no private material.
        created_datetime: Timezone-aware UTC issuance time.
        saved_datetime: Owner/native save confirmation, not possession proof.
        revoked_datetime: Revocation time, or None while authorized.
    """

    uid: UUID
    runtime_uid: UUID
    public_key: bytes
    created_datetime: datetime
    saved_datetime: datetime | None = None
    revoked_datetime: datetime | None = None


@dataclass(frozen=True, slots=True)
class RuntimePossession:
    """Node evidence about one credential; a value, not a new persistent entity.

    The Node stores its proof timestamp alongside the public credential record
    under separate column grants. This value grants no Session or ProjectRole.
    """

    runtime_uid: UUID
    credential_uid: UUID
    established_datetime: datetime
