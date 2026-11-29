"""Project identity and descriptive data."""

from dataclasses import dataclass
from uuid import UUID


@dataclass(frozen=True, slots=True)
class Project:
    id: UUID
    name: str
    description: str
    github_repository: str
