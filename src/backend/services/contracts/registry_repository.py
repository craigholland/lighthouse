"""Define RegistryService's immediately consumed native read capability."""

from typing import Protocol
from uuid import UUID

from src.backend.domain.agent import Agent
from src.backend.domain.registry import AgentRuntime, LocalInstallation
from src.backend.domain.runtime_credential import RuntimeCredential


class RegistryRepository(Protocol):
    """Read/write Backend-owned identities in the caller's explicit transaction.

    The PostgreSQL adapter belongs to MVP-02B. It returns native values, never
    ORM objects, and raises PersistenceError on operational failure. None/empty
    results mean genuine absence. It neither commits nor performs external I/O.
    RegistryService and RuntimeCredentialService consume this port. All methods
    share the injected worker-local Session. Services allocate UUIDs, own atomic
    audit/record scopes and confirm success only after scope exit. Translate
    uniqueness conflicts to RegistryConflictError, never empty data. Locking
    Runtime reads serialize credential replacement/revocation.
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

    def add_installation(self, installation: LocalInstallation) -> None:
        """Stage the single local Machine/Node atomically; reject a competing pair."""
        ...

    def get_agent(self, agent_uid: UUID) -> Agent | None:
        """Return a retained logical identity, or None for genuine absence."""
        ...

    def add_agent(self, agent: Agent) -> None:
        """Stage a logical identity; names are labels, not unique provider IDs."""
        ...

    def get_runtime(self, runtime_uid: UUID, *, for_update: bool = False) -> AgentRuntime | None:
        """Read current administrative state; optionally lock in a write scope."""
        ...

    def add_runtime(self, runtime: AgentRuntime) -> None:
        """Stage a Runtime referencing the local Node and an existing Agent."""
        ...

    def save_runtime(self, runtime: AgentRuntime) -> None:
        """Preserve UID/Agent/Node; save administrative fields or raise absence."""
        ...

    def get_credential(self, credential_uid: UUID) -> RuntimeCredential | None:
        """Read public administrative facts, excluding Node-owned proof columns."""
        ...

    def add_credential(self, credential: RuntimeCredential) -> None:
        """Stage one unique public authorization record; never store private bytes."""
        ...

    def save_credential(self, credential: RuntimeCredential) -> None:
        """Update save/revocation facts only, preserving identity/public key/time."""
        ...
