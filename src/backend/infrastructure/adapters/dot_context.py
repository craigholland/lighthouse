"""Map one approved Dot context to stable role-addressed MCP event input."""

from uuid import UUID

from google.protobuf.json_format import MessageToDict

from src.backend.domain.communication import DeliveryOffer
from src.backend.services.api.communication_wire import write_offer


EVENT_NAME = "lighthouse.message_available"
SUBSCRIPTION_SECONDS = 600


def context_reference(context_uid: UUID) -> str:
    """Name the operator-bound chat independently of Runtime and Session identity.

    This private configuration value is not provider evidence or authentication.
    On every adapter start, the authorized existing chat must establish a fresh
    verified subscription before polling. A new callback does not prove that the
    conversation is unchanged; the bounded acceptance checks that context again.
    """
    return "dot:" + str(context_uid)


def delivery_event(offer: DeliveryOffer, context_uid: UUID) -> dict:
    """Encode the original Message/correlation without internal attribution.

    Input correlation is the stable event ID; creation time remains the timestamp.
    Exclude offer count and disposition; the original Message UID stays in the payload.
    This value is not a HostReceipt: callback success alone establishes neither
    DELIVERED nor READ. The adapter sends an offered event once; ambiguous results
    remain uncertain under the existing Node journal policy, without automatic
    reposting or an idempotent-acceptance declaration.
    """
    translated = write_offer(offer)
    return {
        "eventId": str(offer.correlation_uid),
        "name": EVENT_NAME,
        "timestamp": offer.message.created_datetime.isoformat(),
        "data": {
            "context_uid": str(context_uid),
            "message": MessageToDict(translated.message, preserving_proto_field_name=True),
            "correlation_uid": str(offer.correlation_uid),
        },
        "cursor": None,
    }
