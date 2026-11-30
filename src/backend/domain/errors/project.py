"""Application failure for a missing Project."""



class ProjectNotFoundError(LookupError):
    """The selected project does not exist."""
