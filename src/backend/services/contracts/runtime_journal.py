"""Declare exclusive same-binding atomic Runtime journal ownership."""

from typing import Protocol

from src.backend.domain.runtime_client_attempt import RuntimeJournalBinding, RuntimeJournalState


class RuntimeJournal(Protocol):
    """Use one exclusivity lock for this exact Runtime until the client closes.

    No path or protection-library objects cross this boundary. Corrupt,
    unavailable, misbound or ambiguous state is a RuntimeJournalHeldError;
    callers do not treat any of these failures as an absent journal. A local
    cancellation does not prove the expected revision replacement rolled back.
    """

    async def load(self, binding: RuntimeJournalBinding, *, deadline: float) -> RuntimeJournalState | None:
        """Read and verify the protected exact-binding record, or confirm genuine absence."""
        ...

    async def save(
        self, state: RuntimeJournalState, *, expected_revision: int | None, deadline: float,
    ) -> None:
        """Flush, atomically compare/replace, then verify the intended version by readback.

        Expected None is usable only for explicitly authorized initial setup
        with verified no prior state, never as an alternate recovery route.
        """
        ...

    async def close(self, *, deadline: float) -> None:
        """Release only the Connector's private journal ownership and associated I/O."""
        ...
