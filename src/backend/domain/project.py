"""Own a Project's permanent repository association and Lighthouse metadata."""

from dataclasses import dataclass, replace
from enum import StrEnum
from uuid import UUID


class ProjectState(StrEnum):
    """Administrative Project activity, independent of Runtime participation."""

    ACTIVE = "ACTIVE"
    INACTIVE = "INACTIVE"


@dataclass(frozen=True, slots=True)
class Project:
    """One GitHub repository registered as an immutable Lighthouse Project value.

    Attributes:
        uid: Permanent local UUID, independent of GitHub identity.
        repo_account_uid: Registered owner's local UUID; permanent for this Project.
        github_repository_id: Stable numeric GitHub identity; permanent and globally
            unique among registered Projects, regardless of repository renames.
        github_repository: Last known GitHub-owned owner/repository full name.
            Ordinary descriptive updates cannot change this metadata.
        name: User-editable, Lighthouse-owned display name.
        description: User-editable, Lighthouse-owned text, including an empty value.
        state: Retained lifecycle value; default ACTIVE preserves existing creation.

    Association/descriptive fields are required. Construction performs no coercion, validation or
    provider I/O. Service models validate representations and storage enforces
    relationships/uniqueness. Frozen/slotted values are replaced for edits; no
    provider synchronization or repository reassignment operation exists yet.
    """

    uid: UUID
    repo_account_uid: UUID
    github_repository_id: int
    github_repository: str
    name: str
    description: str
    state: ProjectState = ProjectState.ACTIVE

    def deactivate(self) -> "Project":
        """Retain identity, associations and descriptive fields while pausing work."""
        return self if self.state is ProjectState.INACTIVE else replace(self, state=ProjectState.INACTIVE)

    def reactivate(self) -> "Project":
        """Resume the same retained Project, without re-registering its repository."""
        return self if self.state is ProjectState.ACTIVE else replace(self, state=ProjectState.ACTIVE)
