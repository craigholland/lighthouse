"""Own failures of role-addressed communication and retained receipt evidence."""


class MessageInvariantError(ValueError):
    """A native Message/Envelope or evidence transition violates its contract."""


class CommunicationDeniedError(PermissionError):
    """Current participation, Project scope or role permissions deny an operation."""


class CommunicationNotFoundError(LookupError):
    """A requested Project, role, assignment or visible Message does not exist."""
