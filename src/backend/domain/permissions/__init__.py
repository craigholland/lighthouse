"""Public permission definitions."""

from src.backend.domain.permissions._base import Permission
from src.backend.domain.permissions.message import Message

__all__ = ["Permission", "Message"]
