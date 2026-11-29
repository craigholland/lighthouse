"""Globally registered agent identity, independent of projects and roles."""

from dataclasses import dataclass
from uuid import UUID


@dataclass(frozen=True, slots=True)
class Agent:
    id: UUID
    name: str
    description: str = ""
