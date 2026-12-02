"""Bridge the validated protected journal to exact native Windows byte custody."""

from pathlib import Path

from src.backend.domain.errors.runtime_client import RuntimeJournalHeldError
from src.backend.domain.runtime_client_attempt import RuntimeJournalBinding, RuntimeJournalState
from src.backend.infrastructure.adapters.windows.custody import WindowsJournalChannel
from src.backend.services.models.runtime_journal import binding_entropy, decode_journal, encode_journal


class WindowsRuntimeJournal:
    """Keep one fixed private binding acquired for the Connector lifetime."""

    def __init__(self, channel: WindowsJournalChannel, binding: RuntimeJournalBinding) -> None:
        """Accept an already exclusive channel bound to the public scope."""
        self._channel, self._binding = channel, binding

    @classmethod
    async def open(
        cls, powershell: Path, root: Path, binding: RuntimeJournalBinding, *, deadline: float,
    ) -> WindowsRuntimeJournal:
        """Open the explicit owner-only directory with binding-specific entropy."""
        channel = await WindowsJournalChannel.open(
            powershell, root=root, entropy=binding_entropy(binding), deadline=deadline,
        )
        return cls(channel, binding)

    async def load(self, binding: RuntimeJournalBinding, *, deadline: float) -> RuntimeJournalState | None:
        """Read only the selected scope; missing data remains distinct from held data."""
        if binding != self._binding:
            raise RuntimeJournalHeldError("Runtime journal binding mismatch")
        result = await self._channel.load_bytes(deadline=deadline)
        return None if result is None else decode_journal(result, self._binding)

    async def save(
        self, state: RuntimeJournalState, *, expected_revision: int | None, deadline: float,
    ) -> None:
        """Replace only the expected protected revision, with native durable readback."""
        encoded = encode_journal(state, self._binding)
        await self._channel.replace_bytes(encoded, expected=expected_revision, deadline=deadline)

    async def close(self, *, deadline: float) -> None:
        """Release the private journal process and its exclusive lock."""
        await self._channel.close(deadline=deadline)
