"""Relay replaceable Project-only hints without persisting conversation content."""

from time import monotonic
from uuid import UUID

from redis import Redis
from redis.exceptions import RedisError

from src.backend.domain.errors import messages as error_messages
from src.backend.domain.errors.messaging import DeliveryUnavailableError


class RedisConversationWakeups:
    """Use private Node-local Pub/Sub solely to wake an authoritative replay read."""

    def __init__(self, client: Redis, node_uid: UUID) -> None:
        """Scope channels to the installed Node and its explicit Project."""
        self._client = client
        self._prefix = f"lighthouse:{node_uid}:conversation:"

    def publish(self, project_uid: UUID) -> None:
        """Publish only the Project UID after its journal transaction commits."""
        try:
            self._client.publish(self._prefix + str(project_uid), str(project_uid))
        except RedisError:
            raise DeliveryUnavailableError(error_messages.CONVERSATION_NOTIFICATION_UNAVAILABLE) from None

    def wait(self, project_uid: UUID, timeout_seconds: float) -> None:
        """Wait for a hint or timeout using an owned, always-closed subscription."""
        deadline = monotonic() + timeout_seconds
        try:
            with self._client.pubsub(ignore_subscribe_messages=True) as subscription:
                subscription.subscribe(self._prefix + str(project_uid))
                while (remaining := deadline - monotonic()) > 0:
                    if subscription.get_message(timeout=remaining) is not None:
                        return
        except RedisError:
            raise DeliveryUnavailableError(error_messages.CONVERSATION_SUBSCRIPTION_UNAVAILABLE) from None
