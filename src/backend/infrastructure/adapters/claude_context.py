"""Bind Claude's retained input evidence to the existing native delivery contract."""

from __future__ import annotations

from collections.abc import Iterable
import json
from typing import TYPE_CHECKING
from uuid import UUID

from google.protobuf.json_format import MessageToDict
from lighthouse.common.v1 import communication_pb2 as wire

from src.backend.domain.communication import DeliveryOffer, HostReceipt, ReceiptMilestone
from src.backend.services.api.communication_wire import write_offer

if TYPE_CHECKING:
    from claude_agent_sdk import SessionMessage


INPUT_PREFIX = "LIGHTHOUSE_INPUT "


def context_reference(session_uid: str) -> str:
    """Name an already established Claude context without changing Runtime identity.

    The caller must obtain and verify this ID through the supported SDK session
    interface before TakeNext. A caller-generated UUID alone is not host evidence.
    This value is internal delivery metadata, never a Runtime-facing address.
    """
    return "claude:" + str(UUID(session_uid))


def input_text(offer: DeliveryOffer) -> str:
    """Encode the unchanged role-addressed Message and original correlation.

    Exclude offer_count so a retry compares with precisely the original input.
    The existing wire translator omits internal Runtime/assignment attribution.
    """
    translated = write_offer(offer)
    stable = wire.DeliveryOffer(message=translated.message, correlation_uid=translated.correlation_uid)
    return INPUT_PREFIX + json.dumps(MessageToDict(stable, preserving_proto_field_name=True),
                                    sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def retained_receipt(
    offer: DeliveryOffer, session_uid: str, history: Iterable[SessionMessage],
) -> HostReceipt | None:
    """Return only positive, exact user-input evidence in the intended context.

    SDK history can be incomplete and can return an empty list for an absent
    session. None never establishes non-acceptance or authorizes resubmission.
    An uncertain/reoffered Message with no positive match remains uncertain.
    Conflicting input under the same UID also remains uncertain, even when a
    second row matches. Tool results, assistant output and subagent histories
    cannot establish delivery. This function never establishes READ or executes
    a model turn; explicit authenticated consumption evidence owns READ.
    """
    context_reference(session_uid)
    expected = input_text(offer)
    accepted = False
    for row in history:
        if row.session_id != session_uid:
            return None
        if row.type != "user" or row.parent_tool_use_id is not None:
            continue
        message = row.message
        if not isinstance(message, dict) or message.get("role") != "user":
            continue
        content = message.get("content")
        if isinstance(content, list):
            content = (content[0].get("text") if len(content) == 1 and isinstance(content[0], dict)
                       and content[0].get("type") == "text" else None)
        if not isinstance(content, str) or not content.startswith(INPUT_PREFIX):
            continue
        try:
            saved_uid = json.loads(content[len(INPUT_PREFIX):])["message"]["uid"]
        except (ValueError, KeyError, TypeError):
            return None
        if saved_uid == str(offer.message.uid):
            if content != expected:
                return None
            accepted = True
    return HostReceipt(offer.message.uid, offer.correlation_uid, ReceiptMilestone.DELIVERED) if accepted else None
