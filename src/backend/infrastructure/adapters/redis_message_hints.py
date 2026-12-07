"""Offer disposable post-commit UID hints without relying on queue delivery."""

from uuid import UUID

from redis import Redis
from redis.exceptions import RedisError

from src.backend.domain.errors import messages as error_messages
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
            raise DeliveryUnavailableError(error_messages.MESSAGE_HINT_QUEUE_IS_UNAVAILABLE) from None

    def take_hints(self, limit: int = 100) -> tuple[UUID, ...]:
        """Remove only observed IDs; concurrent observations cannot affect custody."""
        try:
            rows = self._client.xrange(self._stream, count=limit)
            if rows:
                self._client.xdel(self._stream, *(entry_id for entry_id, _ in rows))
        except RedisError:
            raise DeliveryUnavailableError(error_messages.MESSAGE_HINT_QUEUE_IS_UNAVAILABLE) from None
        hints = []
        for _, fields in rows:
            value = fields.get(b"message_uid", fields.get("message_uid"))
            try:
                hints.append(UUID(value.decode("ascii") if isinstance(value, bytes) else value))
            except (UnicodeError, ValueError, AttributeError, TypeError):
                continue  # A malformed hint cannot hide durable work.
        return tuple(hints)

    def rebuild(self, message_uids: tuple[UUID, ...]) -> None:
        """Replace only this Node's transient stream with recovered UID hints."""
        try:
            with self._client.pipeline(transaction=True) as pipe:
                pipe.delete(self._stream)
                for uid in message_uids:
                    pipe.xadd(self._stream, {"message_uid": str(uid)}, maxlen=1024)
                pipe.execute()
        except RedisError:
            raise DeliveryUnavailableError(error_messages.MESSAGE_HINT_QUEUE_IS_UNAVAILABLE) from None
