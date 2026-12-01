"""Own Project absence, registration and permanent-association failure vocabulary."""

from uuid import UUID


class ProjectNotFoundError(LookupError):
    """A Project update or delete selected a record that does not exist.

    ProjectService or its repository raises this subtype with the requested UUID as
    its argument. Read operations instead return None for a missing record;
    storage failures are not reclassified as this exception.
    """


class DuplicateRepositoryError(ValueError):
    """The numeric GitHub repository identity already belongs to a Project.

    Attributes:
        github_repository_id: Repository identity whose registration was rejected.
    """

    def __init__(self, github_repository_id: int) -> None:
        """Retain the conflicting identity without overwriting its existing Project."""
        self.github_repository_id = github_repository_id
        super().__init__(github_repository_id)


class ProjectRepoAccountNotFoundError(LookupError):
    """Creation selected a Repo Account UUID that does not exist in storage.

    Attributes:
        repo_account_uid: Missing local repository-owner identity.
    """

    def __init__(self, repo_account_uid: UUID) -> None:
        """Retain the missing local owner identity; operational failures remain distinct."""
        self.repo_account_uid = repo_account_uid
        super().__init__(repo_account_uid)


class ProjectAssociationError(ValueError):
    """An ordinary save attempted to change an existing Project's association.

    Attributes:
        project_uid: Local Project UUID whose owner, repository ID or full name differed.
    """

    def __init__(self, project_uid: UUID) -> None:
        """Identify the rejected save without changing any stored metadata."""
        self.project_uid = project_uid
        super().__init__(project_uid)
