"""Declare the Session capabilities consumed by transactional Runtime services."""

from datetime import datetime
from typing import Protocol
from uuid import UUID

from src.backend.domain.runtime_operation import (
    ActiveRuntimeAuthority, RuntimeChallenge, RuntimeOperationOutcome, SessionOperation,
)
from src.backend.domain.runtime_session import RuntimeBinding, RuntimeSession


class RuntimeSessionStore(Protocol):
    """Supply native snapshots and one-way mutations, never commit independently.

    Run final policy after the existing installation lock and Registry advisory
    lock, then acquire current rows and sample fresh database time. Duplicate
    insert or constraint failures surface as sanitized PersistenceError; false
    conditional updates are state conflicts, not permission to retry or rebase.
    """

    def authority(self, binding: RuntimeBinding, *, lock: bool) -> ActiveRuntimeAuthority | None:
        """Read one exact eligible graph; lock only inside a serialized write scope."""
        ...

    def now(self) -> datetime:
        """Return fresh PostgreSQL UTC time after any relevant row lock waits."""
        ...

    def operation(self, uid: UUID, *, lock: bool) -> SessionOperation | None:
        """Read a Session proposal/outcome; other operation purposes return no value."""
        ...

    def add_operation(self, operation: SessionOperation) -> None:
        """Add an unproven proposal without reserving an execution slot or fence."""
        ...

    def challenge(self, uid: UUID, *, lock: bool) -> RuntimeChallenge | None:
        """Read one exact Session challenge, locked only within the final write scope."""
        ...

    def add_challenge(self, challenge: RuntimeChallenge) -> None:
        """Append exactly one challenge without establishing Runtime authority."""
        ...

    def challenge_counts(
        self, binding: RuntimeBinding, now: datetime,
    ) -> tuple[int, int, int, int]:
        """Count recent cert/global issuance and outstanding binding/global proofs."""
        ...

    def consume(self, challenge_uid: UUID, now: datetime) -> bool:
        """Consume a live, outstanding challenge once or return false."""
        ...

    def invalidate_pending(self, operation_uid: UUID, now: datetime) -> None:
        """Irreversibly invalidate remaining proofs when an operation is resolved."""
        ...

    def active_slot(self, runtime_uid: UUID) -> RuntimeSession | None:
        """Lock the persisted open execution slot, including a just-expired lease."""
        ...

    def result_session(self, session_uid: UUID, *, lock: bool) -> RuntimeSession | None:
        """Read the original historical Session even after the active slot changes."""
        ...

    def invalidate_integration(self, runtime_uid: UUID, now: datetime) -> None:
        """Fence existing Sessions and their pending work without retiring the enrolled key.

        Call under the Registry lock. Preserve immutable operation results; never
        invalidate an unrelated Runtime or consume an enrollment/transition proof.
        """
        ...

    def advance(self, runtime_uid: UUID, expected: int, proposed: int) -> bool:
        """Conditionally advance exactly the already-validated Runtime counter."""
        ...

    def add_session(self, session: RuntimeSession) -> None:
        """Install the authorized Session only after closure of a prior open slot."""
        ...

    def terminate(self, session_uid: UUID, now: datetime, reason: str) -> bool:
        """Close an exact open Session once; never renew or overwrite history."""
        ...

    def finish(self, operation_uid: UUID, outcome: RuntimeOperationOutcome,
               now: datetime, result_uid: UUID | None) -> bool:
        """Persist one terminal receipt; false denotes already terminal or absent."""
        ...

    def mark_initial_challenge(self, operation_uid: UUID, challenge_uid: UUID) -> bool:
        """Retain the first issued challenge unchanged; false means already recorded."""
        ...

    def verify_replacement(self, operation_uid: UUID, now: datetime) -> bool:
        """Mark possession of the proposing execution without replacing the Session."""
        ...

    def approve_replacement(self, operation_uid: UUID, session_uid: UUID, grant_uid: UUID,
                            deadline: datetime) -> bool:
        """Store one exact Owner approval under its original authorization scope."""
        ...
