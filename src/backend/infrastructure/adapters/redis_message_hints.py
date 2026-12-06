"""Offer disposable post-commit UID hints without relying on queue delivery."""

from uuid import UUID

from redis import Redis
from redis.exceptions import RedisError

from src.backend.domain.errors.messaging import DeliveryUnavailableError


class RedisMessageHints:
    """Keep a bounded replaceable stream scoped to the Node, not message storage."""

    def __init__(self, client: Redis, node_uid: UUID) -> None:
        """Reuse the Node's infrastructure client rather than a SQL worker."""
        self._client = client
        self._stream = f"lighthouse:{node_uid}:message-hints"

    def offer(self, message_uid: UUID) -> None:
        """Publish only a UID; the journal remains authoritative if Redis fails."""
        try:
            self._client.xadd(self._stream, {"message_uid": str(message_uid)}, maxlen=1024)
        except RedisError:
            raise DeliveryUnavailableError("Message hint queue is unavailable") from None
