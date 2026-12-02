"""Define denial vocabulary for exact Runtime Session proposals."""


class RuntimeSessionConflictError(Exception):
    """The submitted proposal no longer matches authoritative Runtime state.

    This exception alone does not assert terminal failure has been persisted.
    A service must record a terminal result and invalidate outstanding proof
    before presenting that assertion to the client.
    """
