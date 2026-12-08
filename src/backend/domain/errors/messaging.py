"""Own failures of role-addressed communication and retained receipt evidence."""


class MessageInvariantError(ValueError):
    """A native Message/Envelope or evidence transition violates its contract."""


class MessageConflictError(ValueError):
    """An accepted Message UID was reused with different immutable fields."""


class CommunicationDeniedError(PermissionError):
    """Current participation, Project scope or role permissions deny an operation."""


class CommunicationNotFoundError(LookupError):
    """A requested Project, role, assignment or visible Message does not exist."""


class ConversationResetRequiredError(ValueError):
    """A resume cursor belongs to another view; replay from the empty cursor."""


class DeliveryUnavailableError(RuntimeError):
    """A replaceable queue or supported input boundary is currently unavailable."""


class AppServerUnavailable(RuntimeError):
    """The host could not establish a supported context or input outcome."""
