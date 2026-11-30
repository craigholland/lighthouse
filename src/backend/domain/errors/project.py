"""Own the application-level missing-Project failure independently of storage."""



class ProjectNotFoundError(LookupError):
    """A Project update or delete selected a record that does not exist.

    ProjectService raises this LookupError subtype with the requested UUID as
    its argument. Read operations instead return None for a missing record;
    storage failures are not reclassified as this exception.
    """
