"""Validate independently retained trust evidence before exceptional Owner recovery."""

from dataclasses import replace
from datetime import datetime
from typing import Protocol
from uuid import UUID

from src.backend.domain.errors.owner_security import OwnerRecoveryRequiredError
from src.backend.domain.owner_operator import OperatorBinding
from src.backend.domain.owner_security import SecurityMode
from src.backend.domain.runtime_trust_inventory import RuntimeRecoveryReceipt, RuntimeTrustInventory
from src.backend.services.contracts.registry_repository import RegistryRepository
from src.backend.services.contracts.runtime_trust_store import RuntimeTrustStore


class ProtectedTrustReader(Protocol):
    """Read held public evidence and its measured digest, outside transactions."""

    def read(self) -> tuple[RuntimeTrustInventory,str]:
        """Hold closed if the exact external inventory is absent or invalid."""
        ...


class RuntimeTrustRecovery:
    """Bind exceptional retirement to the existing protected control and transaction."""

    def __init__(self, store: RuntimeTrustStore, registry: RegistryRepository,
                 recovery: ProtectedTrustReader, restore: ProtectedTrustReader) -> None:
        """Use separate protected restore capture and current recovery intent files."""
        self._store, self._registry = store,registry
        self._recovery, self._restore = recovery,restore

    def prepare(self, binding: OperatorBinding, restore_intent: UUID | None = None) -> tuple[RuntimeTrustInventory,str]:
        """Read both protected records as needed before doing any final database work."""
        current,digest = self._recovery.read()
        if (binding.mode is not SecurityMode.RECOVERY_PENDING
                or current.installation_uid != binding.installation_uid
                or current.owner_uid != binding.owner_uid or current.source_epoch != binding.prior_epoch
                or current.recovery_operation_uid != binding.operation_uid
                or current.restore_intent_uid != restore_intent):
            raise OwnerRecoveryRequiredError()
        if current.restore_intent_uid is None:
            if current.source_database != binding.database or current.operation_uid != binding.operation_uid:
                raise OwnerRecoveryRequiredError()
        else:
            captured,_ = self._restore.read()
            if captured != replace(current,recovery_operation_uid=None):
                raise OwnerRecoveryRequiredError()
        return current,digest

    def serialize(self) -> None:
        """Acquire the Registry gate after the exclusive installation transition."""
        self._registry.serialize()

    def reconcile(self, binding: OperatorBinding, evidence: tuple[RuntimeTrustInventory,str],
                  now: datetime) -> RuntimeRecoveryReceipt:
        """With the inherited exclusive installation gate held, retire prior Runtime authority."""
        inventory,digest = evidence
        return self._store.reconcile(inventory,epoch=binding.next_epoch,
                                    operation_uid=binding.operation_uid,digest=digest,now=now)

    def receipt(self, binding: OperatorBinding, evidence: tuple[RuntimeTrustInventory,str]) -> RuntimeRecoveryReceipt:
        """Compare against the exact invariant digest in the original committed transaction."""
        receipt = self._store.receipt(binding.operation_uid)
        if receipt is None or receipt.inventory_digest!=evidence[1] or receipt.authority_epoch!=binding.next_epoch:
            raise OwnerRecoveryRequiredError()
        return receipt
