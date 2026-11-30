"""Message permission definitions; no messaging behavior."""

from src.backend.domain.permissions._base import Permission


class Message(Permission):
    send = (
        "message.send",
        "Allows a project role to send messages to other project roles.",
    )
    read = (
        "message.read",
        "Allows a project role to read messages addressed to it.",
    )
    acknowledge = (
        "message.acknowledge",
        "Allows a project role to acknowledge message receipt.",
    )
