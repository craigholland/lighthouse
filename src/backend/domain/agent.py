"""Own global agent identity independently of project membership or providers."""

from dataclasses import dataclass
from uuid import UUID


@dataclass(frozen=True, slots=True)
class Agent:
    """An immutable identity for an agent registered at application scope.

    Attributes:
        uid: Local identity, independent of any provider account or project role.
        name: Display name supplied by the caller.
        description: Optional descriptive text, empty by default.

    The dataclass supplies frozen/slotted storage, not registration, validation
    or assignment behavior.
    """

    uid: UUID
    name: str
    description: str = ""
