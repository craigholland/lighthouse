"""Read only the exact selected Codex metadata via a pinned Windows helper channel."""
import asyncio
from pathlib import Path
from uuid import UUID, uuid4

from src.backend.domain.errors.runtime_client import RuntimeClientProtocolError, RuntimeTransportUnconfirmedError
from src.backend.domain.runtime_presence import ConnectorHealth, ContextAvailability, OperationalState
from src.backend.domain.runtime_provider_observation import ProviderFacts
from src.backend.infrastructure.adapters.windows.runtime_helper import WindowsRuntimeHelper
from src.backend.services.models.runtime_presence import ObservationDiagnostic

_PINNED_SCHEMA = "b10b8bc4435e24ea060b2b3f5e6126f651f6412f5c94929d3eea742b5b9d1387"


class WindowsCodexMetadataObserver:
    """Own only a local metadata WebSocket, never the provider process or Agent."""

    def __init__(self, powershell: Path, socket_path: Path, context_uid: UUID, *,
                 schema_digest: str, expected_user_agent: str) -> None:
        """Require explicit pinned public inventory; absence cannot select another host."""
        if (not powershell.is_absolute() or not socket_path.is_absolute()
                or schema_digest != _PINNED_SCHEMA or not expected_user_agent):
            raise RuntimeClientProtocolError("Unsupported Windows observer profile")
        self._powershell = powershell
        self._configuration = dict(channel="observer", socket_path=str(socket_path), context_uid=str(context_uid),
                                   schema_digest=schema_digest, expected_user_agent=expected_user_agent)
        self._helper: WindowsRuntimeHelper | None = None
        self._generation = uuid4()

    async def read(self, *, deadline: float) -> tuple[UUID, ProviderFacts]:
        """Return only finite facts for the selected thread and exact protocol profile."""
        if self._helper is None:
            self._helper = await WindowsRuntimeHelper.open(self._powershell, self._configuration, deadline=deadline)
            self._generation = uuid4()
        try:
            raw = await self._helper.exchange({"action":"observe"}, deadline=deadline)
            if set(raw) != {"health", "availability", "operation", "diagnostic"}:
                raise RuntimeClientProtocolError("Invalid observer scope")
            diagnostic = raw["diagnostic"]
            if diagnostic is not None:
                diagnostic = ObservationDiagnostic(diagnostic).value
            return self._generation, ProviderFacts(ConnectorHealth(raw["health"]),
                ContextAvailability(raw["availability"]), OperationalState(raw["operation"]), diagnostic)
        except (RuntimeClientProtocolError, RuntimeTransportUnconfirmedError, ValueError, TypeError):
            await self.close(deadline=asyncio.get_running_loop().time()+2)
            raise RuntimeClientProtocolError("Read-only metadata observation unavailable") from None

    async def close(self, *, deadline: float) -> None:
        """Abort only the explicit observer pipe and its owned local helper."""
        helper, self._helper = self._helper, None
        if helper is not None:
            await helper.close(deadline=deadline)
