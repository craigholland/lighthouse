"""Declare the three approved messaging capabilities without implementing messaging."""

from src.backend.domain.permissions._base import Permission


class Message(Permission):
    """Canonical send, read and receipt-acknowledgement permission definitions.

    Values are stable capability vocabulary for project roles. Declaring a member
    does not deliver messages, grant access or enforce role permissions.
    Acknowledge covers explicit Agent receipt evidence, including the legacy
    DELIVERED acknowledgement and READ. Programmatic host delivery confirmation
    is separate evidence for an already admitted handoff, not this permission.
    """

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
