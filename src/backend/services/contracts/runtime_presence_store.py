"""Describe the shared current-lease projection for Runtime authority consumers."""

from typing import Protocol
from uuid import UUID

from src.backend.domain.runtime_presence import RuntimeSessionPresence


class RuntimePresenceStore(Protocol):
    """Join the caller's Session scope; do not publish a second execution slot.

    Write callers take the existing installation and Registry locks before
    locking rows and revalidate authority with fresh database time. Backend
    callers alone may request the execution verifier. Implementations sanitize
    storage failures and do not retry or commit independently.
    """

    def current(
        self, session_uid: UUID, *, lock: bool, include_verifier: bool,
    ) -> RuntimeSessionPresence | None:
        """Read an exact Session's projection without consulting historic receipt verifiers."""
        ...

    def add(self, presence: RuntimeSessionPresence) -> None:
        """Record initial state in the same transaction as the immutable Session receipt."""
        ...
