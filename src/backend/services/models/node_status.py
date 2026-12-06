"""Represent Node availability observations at the application boundary."""

from pydantic import BaseModel, ConfigDict

from src.backend.domain.node_status import NodeAvailability
from src.backend.domain.registry import Node


class NodeStatus(BaseModel):
    """Present desired mode separately from readiness, without another identity.

    Attributes:
        node: Stable identity being observed, including its Machine association.
        desired_mode: Last established desired mode, independent of readiness.
        ready: Whether the required checks establish readiness.
        postgres_ready: Whether persistent authority is currently available.
        redis_ready: Whether required transient participation state is available.
        interfaces_ready: Whether real gRPC/MCP listeners have started.
        detail: Safe diagnostic explanation; never include protected configuration.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")
    node: Node | None
    desired_mode: NodeAvailability | None
    ready: bool
    postgres_ready: bool
    redis_ready: bool
    interfaces_ready: bool = False
    detail: str
