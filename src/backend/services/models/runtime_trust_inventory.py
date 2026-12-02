"""Validate a finite public inventory without accepting verifier or key material."""

from hashlib import sha256
import json
from typing import Annotated, Literal, Self

from pydantic import AwareDatetime, Field, model_validator

from src.backend.domain.owner_security import DatabaseIdentity
from src.backend.domain.runtime_trust_inventory import (
    INVENTORY_MAX_BYTES, INVENTORY_MAX_ENTRIES, RuntimeTrustInventory, TrustEntry, TrustKind,
)
from src.backend.services.models.runtime_enrollment import Fingerprint
from src.backend.services.models.runtime_sessions import Epoch, ProtocolModel, Uid


class TrustEntryView(ProtocolModel):
    """Validate the finite public fields for each trust category."""

    kind: TrustKind
    uid: Uid
    state: str
    fingerprint: Fingerprint | None = None
    epoch: Epoch | None = None
    runtime_uid: Uid | None = None
    machine_uid: Uid | None = None
    leaf_key_fingerprint: Fingerprint | None = None
    issuer_serial_digest: Fingerprint | None = None

    @model_validator(mode="after")
    def shape(self) -> Self:
        """Do not let a lifecycle row masquerade as an issued credential."""
        kind = self.kind
        issued = kind in (TrustKind.RUNTIME_KEY, TrustKind.MACHINE_CERTIFICATE)
        tombstone = kind in (TrustKind.RETIRED_KEY, TrustKind.RETIRED_CERTIFICATE,
                             TrustKind.RETIRED_MACHINE_KEY, TrustKind.RETIRED_ISSUER_SERIAL)
        needs_runtime = kind in (TrustKind.RUNTIME_KEY, TrustKind.ASSOCIATION)
        needs_machine = kind in (TrustKind.MACHINE_CERTIFICATE, TrustKind.ASSOCIATION)
        statuses = {
            TrustKind.RUNTIME_KEY: ("active","candidate","revoked"),
            TrustKind.MACHINE_CERTIFICATE: ("active","registered","revoked"),
            TrustKind.AGENT: ("active","suspended","retired"),
            TrustKind.RUNTIME: ("active","pending_enrollment","suspended","retired"),
            TrustKind.MACHINE: ("active","suspended","retired"),
            TrustKind.ASSOCIATION: ("open","closed"),
            TrustKind.RETIRED_KEY: ("revoked",),
            TrustKind.RETIRED_CERTIFICATE: ("revoked",),
            TrustKind.RETIRED_MACHINE_KEY: ("revoked",),
            TrustKind.RETIRED_ISSUER_SERIAL: ("revoked",),
        }
        if (self.state not in statuses[kind]
                or (self.fingerprint is not None) != (issued or tombstone)
                or (self.epoch is not None) != (issued or tombstone)
                or (self.runtime_uid is not None) != needs_runtime
                or (self.machine_uid is not None) != needs_machine
                or (self.leaf_key_fingerprint is not None) != (kind is TrustKind.MACHINE_CERTIFICATE)
                or (self.issuer_serial_digest is not None) != (kind is TrustKind.MACHINE_CERTIFICATE)):
            raise ValueError("Invalid public trust inventory item")
        return self

    def native(self) -> TrustEntry:
        """Convert validated public metadata into a native snapshot row."""
        return TrustEntry(self.kind,self.uid,self.state,self.fingerprint,self.epoch,self.runtime_uid,self.machine_uid,
                          self.leaf_key_fingerprint,self.issuer_serial_digest)


class RuntimeTrustInventoryView(ProtocolModel):
    """Bind bounded canonical public metadata to the protected capture and recovery."""

    version: Literal[1]
    installation_uid: Uid
    owner_uid: Uid
    source_system_identifier: Annotated[int,Field(strict=True,gt=0,lt=2**64)]
    source_database_oid: Annotated[int,Field(strict=True,gt=0,lt=2**32)]
    source_epoch: Epoch
    operation_uid: Uid
    restore_intent_uid: Uid | None
    recovery_operation_uid: Uid | None
    captured_at: AwareDatetime
    entries: Annotated[tuple[TrustEntryView,...],Field(max_length=INVENTORY_MAX_ENTRIES)]
    allowlist: Annotated[tuple[Fingerprint,...],Field(max_length=INVENTORY_MAX_ENTRIES)]

    @model_validator(mode="after")
    def complete(self) -> Self:
        """Reject conflicting identities, oversize evidence and cross-epoch rows."""
        identities = {(entry.kind,entry.uid) for entry in self.entries}
        credentials = {(entry.kind,entry.fingerprint) for entry in self.entries if entry.fingerprint is not None}
        if (len(self.entries)+len(self.allowlist)>INVENTORY_MAX_ENTRIES
                or len(identities)!=len(self.entries) or len(set(self.allowlist))!=len(self.allowlist)
                or len(credentials)!=sum(entry.fingerprint is not None for entry in self.entries)
                or any(entry.epoch is not None and entry.epoch>self.source_epoch for entry in self.entries)
                or (self.restore_intent_uid is None and self.operation_uid != self.recovery_operation_uid)
                or (self.restore_intent_uid is not None and self.operation_uid != self.restore_intent_uid)):
            raise ValueError("Invalid or incomplete Runtime trust inventory")
        return self

    def native(self) -> RuntimeTrustInventory:
        """Translate versioned wire fields into the store's immutable public value."""
        return RuntimeTrustInventory(self.installation_uid,self.owner_uid,
            DatabaseIdentity(self.source_system_identifier,self.source_database_oid),self.source_epoch,
            self.operation_uid,self.restore_intent_uid,self.recovery_operation_uid,self.captured_at,
            tuple(e.native() for e in self.entries),self.allowlist)

    @classmethod
    def from_inventory(cls, value: RuntimeTrustInventory) -> Self:
        """Do not serialize any infrastructure record or secret-bearing object."""
        return cls(version=1,installation_uid=value.installation_uid,owner_uid=value.owner_uid,
            source_system_identifier=value.source_database.system_identifier,source_database_oid=value.source_database.database_oid,
            source_epoch=value.source_epoch,operation_uid=value.operation_uid,restore_intent_uid=value.restore_intent_uid,
            recovery_operation_uid=value.recovery_operation_uid,captured_at=value.captured_at,
            entries=tuple(TrustEntryView(kind=e.kind,uid=e.uid,state=e.state,fingerprint=e.fingerprint,
                epoch=e.epoch,runtime_uid=e.runtime_uid,machine_uid=e.machine_uid,
                leaf_key_fingerprint=e.leaf_key_fingerprint,issuer_serial_digest=e.issuer_serial_digest)
                for e in value.entries),
            allowlist=value.allowlist)


def inventory_bytes(value: RuntimeTrustInventory) -> bytes:
    """Encode one entire export or fail closed without truncation."""
    raw = RuntimeTrustInventoryView.from_inventory(value).model_dump_json().encode("utf-8")
    if not 0<len(raw)<=INVENTORY_MAX_BYTES:
        raise ValueError("Runtime trust inventory exceeds the byte bound")
    return raw


def parse_inventory(raw: bytes) -> tuple[RuntimeTrustInventory,str]:
    """Return validated inventory plus the digest of exact protected bytes."""
    if not 0<len(raw)<=INVENTORY_MAX_BYTES:
        raise ValueError("Runtime trust inventory exceeds the byte bound")
    def unique(pairs: list[tuple[str,object]]) -> dict[str,object]:
        """Reject duplicate fields anywhere rather than trusting last-write-wins JSON."""
        result = dict(pairs)
        if len(result)!=len(pairs):
            raise ValueError("Duplicate inventory member")
        return result

    content = json.loads(raw.decode("utf-8"),object_pairs_hook=unique)
    return RuntimeTrustInventoryView.model_validate(content).native(),sha256(raw).hexdigest()
