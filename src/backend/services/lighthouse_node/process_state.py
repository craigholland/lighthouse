"""Retain one Node process's readiness/recovery flags without sharing Sessions."""

from threading import RLock


class NodeProcessState:
    """Small shared execution state, explicitly injected into worker-local Services.

    Interfaces become ready only after actual gRPC/MCP listeners start. Startup
    or dependency loss requires transient-state reconciliation before admission.
    These flags contain no identity authority or durable configuration.
    """

    def __init__(self) -> None:
        """Start closed until real listeners and dependency checks establish readiness."""
        self.lock = RLock()
        self.authentication_lock = RLock()
        self.interfaces_ready = False
        self.reconciliation_required = True
