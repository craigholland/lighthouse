"""Establish registry reads and explicit temporary registration API concepts.

The Owner authorized documented stubs for MVP-01A. Reads consume the real
application contracts; mutations deliberately raise until MVP-02 establishes
Owner authority, audit and PostgreSQL writes. Nothing here is wired into the
current HTTP application or supplies a successful fake enrollment.
"""

from src.backend.services.contracts.registry_repository import RegistryRepository
from src.backend.services.contracts.transaction import TransactionManager
from src.backend.services.models.registry import (
    AgentRegistration,
    LocalInstallationCreate,
    RegistryView,
    RuntimeRegistration,
)


class RegistryService:
    """Own local administrative registration, independent of Runtime operations."""

    def __init__(self, repository: RegistryRepository, transactions: TransactionManager) -> None:
        """Retain explicitly injected, same-worker read and transaction capabilities."""
        self._repository = repository
        self._transactions = transactions

    def snapshot(self) -> RegistryView:
        """Read retained identities without treating metadata as operational health.

        Returns:
            A validated view, including a genuinely empty/uninitialized registry.

        Raises:
            PersistenceError: Reads or transaction completion fail. It propagates
                rather than becoming empty data. Repositories never commit.
        """
        with self._transactions.transaction(read_only=True):
            return RegistryView(
                installation=self._repository.get_installation(),
                agents=self._repository.list_agents(),
                runtimes=self._repository.list_runtimes(),
            )

    def initialize_local_installation(self, request: LocalInstallationCreate) -> RegistryView:
        """Reserve the local initialization API; no identities are persisted yet.

        Args:
            request: Owner-host label; application-generated UUIDs come in MVP-02.

        Raises:
            NotImplementedError: Temporary MVP-01A stub. MVP-02A finalizes the
                mutation contract and MVP-02B supplies atomic persistence/audit.
        """
        raise NotImplementedError("MVP-02: local installation persistence is not implemented")

    def register_agent(self, request: AgentRegistration) -> RegistryView:
        """Reserve logical registration without creating fake administrative state.

        Args:
            request: Logical identity metadata, separate from provider credentials.

        Raises:
            NotImplementedError: Temporary MVP-01A stub awaiting MVP-02 contracts.
        """
        raise NotImplementedError("MVP-02: Agent registration is not implemented")

    def register_runtime(self, request: RuntimeRegistration) -> RegistryView:
        """Reserve Runtime registration; it does not authenticate or assign a role.

        Args:
            request: Existing Agent reference and independently identified context.

        Raises:
            NotImplementedError: Temporary MVP-01A stub awaiting MVP-02 contracts.
        """
        raise NotImplementedError("MVP-02: Runtime registration is not implemented")
