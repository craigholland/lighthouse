"""Bound public Registry errors without exposing database or request internals."""


class RegistryNotFoundError(Exception):
    """A required Registry identity does not exist."""


class RegistryConflictError(Exception):
    """Current lifecycle or association state does not allow this operation."""
