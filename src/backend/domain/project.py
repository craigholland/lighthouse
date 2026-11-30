"""Own framework-independent Project identity and descriptive metadata."""

from dataclasses import dataclass
from uuid import UUID


@dataclass(frozen=True, slots=True)
class Project:
    """An immutable project record, without persistence or provider behavior.

    Attributes:
        id: Stable local identity preserved across descriptive updates.
        name: Caller-supplied display name.
        description: Descriptive text; an empty value is representable.
        github_repository: Repository reference, without an existence check.

    Construction performs no coercion or validation. Service input models own
    validation; frozen/slotted storage prevents ordinary attribute replacement.
    """

    id: UUID
    name: str
    description: str
    github_repository: str
