"""Own the registry's local identity association failure."""


class LocalInstallationAssociationError(ValueError):
    """A constructed or restored local Node references a different Machine."""
