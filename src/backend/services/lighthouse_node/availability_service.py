"""Establish the Node status API concept before the MVP-03 process exists.

This explicitly temporary preview is not mounted in any running API. It returns
unready diagnostic data, not successful checks, authenticated authority or a
persisted mode. MVP-03/08 replace the preview with PostgreSQL-owned state and
actual dependency observations. Docker Compose remains the process owner.
"""

from src.backend.domain.node_status import NodeAvailability
from src.backend.domain.registry import Node
from src.backend.services.models.node_status import NodeStatus


class NodeAvailabilityService:
    """Expose an honest temporary status value for the next Node consumer."""

    def __init__(self, node: Node, desired_mode: NodeAvailability = NodeAvailability.ENABLED) -> None:
        """Retain a proposed identity/mode without accessing infrastructure.

        Args:
            node: Stable identity; no process or Machine discovery occurs.
            desired_mode: Preview value. Real startup must load persisted Owner
                intent, using ENABLED only for first-install initialization.
        """
        self._node = node
        self._desired_mode = desired_mode

    def get_status(self) -> NodeStatus:
        """Return deliberately faked, unready data documenting unimplemented checks.

        Returns:
            A preview with all readiness checks false. It must not be interpreted
            as a live health probe or grant participation. No state is persisted.
        """
        return NodeStatus(
            node=self._node,
            desired_mode=self._desired_mode,
            ready=False,
            postgres_ready=False,
            redis_ready=False,
            detail="MVP-01A preview: startup and dependency checks are not implemented",
        )
