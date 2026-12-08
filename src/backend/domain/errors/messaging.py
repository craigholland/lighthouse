"""Own failures of role-addressed communication and retained receipt evidence."""

from src.backend.domain.errors import messages as error_messages


class SubmissionUncertainError(RuntimeError):
    """An exact-Message submission exhausted recovery without proving its outcome.

    A subsequent authority rejection cannot establish whether an earlier request
    committed. Callers retain the original Message and report outcome_unknown;
    they must not prepare a replacement or treat this as confirmed non-acceptance.
    """

    def __init__(self):
        """Expose no transport diagnostics or protected request information."""
        super().__init__(error_messages.COMM_UNCONFIRMED)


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


class ContextUnavailable(RuntimeError):
    """Stop claiming work without exposing checkpoint or model contents."""
