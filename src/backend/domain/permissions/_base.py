"""Own canonical string permission definitions and human-readable metadata."""

from enum import StrEnum
from typing import Self


class Permission(StrEnum):
    """A memberless string-enum base for declared application capabilities.

    Subclasses supply canonical values and descriptions. Instances are permission
    definitions, not grants, policy checks or an enforcement mechanism.

    Attributes:
        description: Human-readable explanation attached to each enum member.
    """

    description: str

    def __new__(cls, value: str, description: str) -> Self:
        """Create a string member and retain its explanatory metadata.

        Args:
            value: Canonical permission string used by StrEnum conversion/equality.
            description: Human-readable meaning of that declared capability.

        Returns:
            The enum member with its canonical value and description attached.
        """
        member = str.__new__(cls, value)
        member._value_ = value
        member.description = description
        return member
