"""Validate evidence at the Runtime host-delivery boundary."""

from src.backend.domain.communication import DeliveryOffer, HostReceipt
from src.backend.domain.errors import messages as error_messages
from src.backend.domain.errors.messaging import MessageInvariantError
from src.backend.services.contracts.communications import RuntimeGateway


def deliver_to_host(offer: DeliveryOffer, gateway: RuntimeGateway) -> HostReceipt | None:
    """Validate the host gateway's evidence for this exact offered input.

    The caller owns polling and authenticated confirmation. None preserves
    uncertainty. This helper does not touch Node state or infer READ.
    """
    receipt = gateway.accept(offer)
    if receipt is not None and (receipt.message_uid != offer.message.uid
                                or receipt.correlation_uid != offer.correlation_uid):
        raise MessageInvariantError(error_messages.HOST_RECEIPT_MISMATCH)
    return receipt
