"""Expose Permission and the Message permission enum as the public definitions.

Importing these names establishes no messaging or enforcement runtime.
"""

from src.backend.domain.permissions._base import Permission
from src.backend.domain.permissions.message import Message

__all__ = ["Permission", "Message"]
