"""Declare finite errors for Owner integration changes and current presence."""


class RuntimeIntegrationConflictError(Exception):
    """The exact Owner selection, current binding, or association no longer matches."""


class RuntimePresenceConflictError(Exception):
    """The submitted intent or proof does not match current Session authority."""


class RuntimePresenceDetailExpiredError(Exception):
    """A known closed intent is below the retained-detail boundary."""


class PresenceAdmissionHeldError(Exception):
    """No new proof may be issued because the database clock regressed."""


class PresenceAdmissionExhaustedError(Exception):
    """The approved class or shared pair cannot allocate another proof."""
