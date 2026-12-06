"""Define RegistryService's immediately consumed native read capability."""

from typing import Protocol

from src.backend.domain.agent import Agent
from src.backend.domain.registry import AgentRuntime, LocalInstallation


class RegistryRepository(Protocol):
    """Read Backend-owned identities in the caller's explicit transaction.

    The PostgreSQL adapter belongs to MVP-02B. It returns native values, never
    ORM objects, and raises PersistenceError on operational failure. None/empty
    results mean genuine absence. It neither commits nor performs external I/O.
    This read contract does not allocate identities, enroll credentials or infer
    Runtime health. Mutation capabilities are finalized in MVP-02A, not guessed
    from this prototype. All methods use the same injected worker-local Session.
    """

    def get_installation(self) -> LocalInstallation | None:
        """Return the configured local pair, or None before initialization."""
        ...

    def list_agents(self) -> tuple[Agent, ...]:
        """Return retained logical identities, with no ordering guarantee."""
        ...

    def list_runtimes(self) -> tuple[AgentRuntime, ...]:
        """Return retained Runtime identities, including suspended/retired ones."""
        ...
