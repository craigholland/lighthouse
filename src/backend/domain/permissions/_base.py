"""Canonical string permission definitions with descriptive metadata."""

from enum import StrEnum
from typing import Self


class Permission(StrEnum):
    description: str

    def __new__(cls, value: str, description: str) -> Self:
        member = str.__new__(cls, value)
        member._value_ = value
        member.description = description
        return member
