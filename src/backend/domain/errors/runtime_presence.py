"""Declare finite errors for Owner integration changes and current presence."""


class RuntimeIntegrationConflictError(Exception):
    """The exact Owner selection, current binding, or association no longer matches."""


class RuntimePresenceConflictError(Exception):
    """The submitted intent or proof does not match current Session authority."""


class RuntimePresenceDetailExpiredError(Exception):
    """A known closed intent is below the retained-detail boundary."""
