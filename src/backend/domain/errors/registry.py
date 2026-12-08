"""Own registry/enrollment failures without infrastructure or protected payloads."""


class LocalInstallationAssociationError(ValueError):
    """A constructed or restored local Node references a different Machine."""


class RegistryNotFoundError(Exception):
    """The requested administrative identity genuinely does not exist."""


class RegistryConflictError(Exception):
    """Current registration or credential authority prevents the operation."""


class CredentialDownloadUnavailableError(Exception):
    """A one-use download is missing, expired, already consumed or no longer current."""


class RuntimeKeyGenerationError(Exception):
    """The established cryptographic library could not generate the requested key."""


class NodeUnavailableError(Exception):
    """Node evidence is currently unavailable; do not infer absence or possession."""
