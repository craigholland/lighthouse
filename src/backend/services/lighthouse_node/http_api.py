"""Expose narrow FastAPI health and the official SDK's authenticated MCP app."""

from contextlib import asynccontextmanager

import anyio
from fastapi import FastAPI
from fastapi.responses import JSONResponse
from mcp.server.auth.middleware.auth_context import get_access_token
from mcp.server.auth.provider import AccessToken
from mcp.server.auth.settings import AuthSettings
from mcp.server.lowlevel import Server
from mcp.server.transport_security import TransportSecuritySettings
from pydantic import AnyHttpUrl

from src.backend.domain.errors import messages as error_messages
from src.backend.domain.errors.messaging import CommunicationDeniedError, CommunicationNotFoundError, MessageConflictError
from src.backend.domain.errors.persistence import PersistenceError
from src.backend.domain.errors.registry import NodeUnavailableError
from src.backend.domain.errors.runtime_participation import RuntimeAccessDeniedError
from src.backend.services.api.communication_tools import install_tools
from src.backend.services.lighthouse_node.communication_grpc import runtime_operation
from src.backend.services.lighthouse_node.composition import NodeWorkers
from src.backend.services.models.communications import MAX_REQUEST_BYTES


class RuntimeTokenVerifier:
    """Implement the SDK token hook with fresh Lighthouse Session authority."""

    def __init__(self, workers: NodeWorkers) -> None:
        """Retain only the worker factory, never a database Session."""
        self.workers = workers

    async def verify_token(self, token: str) -> AccessToken | None:
        """Verify on the worker that opens PostgreSQL; no MCP identity fallback."""
        if not 1 <= len(token) <= 256 or not token.isascii():
            return None
        try:
            access = await anyio.to_thread.run_sync(
                self.workers.runtime_call, lambda service: service.get_access(token),
            )
        except RuntimeAccessDeniedError:
            return None
        identity = str(access.runtime_uid)
        return AccessToken(token=token, client_id=identity, subject=identity, scopes=["runtime"],
                           expires_at=int(access.expires_datetime.timestamp()))


class _DependencyFailures:
    """Translate unavailable dependencies outside the SDK bearer middleware."""

    def __init__(self, app) -> None:
        """Retain the official SDK ASGI app."""
        self.app = app

    async def __call__(self, scope, receive, send) -> None:
        """Reject unavailable verification without exposing transport or DSN details."""
        try:
            await self.app(scope, receive, send)
        except (PersistenceError, NodeUnavailableError):
            await JSONResponse({"detail": "Node authority is unavailable"}, status_code=503,
                               headers={"Cache-Control": "no-store"})(scope, receive, send)


def make_http_app(workers: NodeWorkers) -> FastAPI:
    """Mount bounded official SDK tools and health without a custom OAuth flow."""
    loopback = ["127.0.0.1", "127.0.0.1:*", "localhost", "localhost:*", "[::1]", "[::1]:*"]
    server = Server("Lighthouse Node")

    async def execute(method, request):
        """Run the same worker-local Service operation as Runtime gRPC."""
        token = get_access_token()
        if token is None:
            return {"error": error_messages.CURRENT_RUNTIME_AUTHORITY_IS_REQUIRED}
        try:
            return await anyio.to_thread.run_sync(
                workers.communications_call, lambda graph: runtime_operation(graph, method, request, token.token),
            )
        except MessageConflictError:
            return {"error": error_messages.MESSAGE_UID_IDENTIFIES_A_DIFFERENT_MESSAGE}
        except (CommunicationDeniedError, CommunicationNotFoundError, RuntimeAccessDeniedError, ValueError):
            return {"error": error_messages.COMMUNICATION_REQUEST_IS_INVALID_OR_NOT_AUTHORIZED}
        except (PersistenceError, NodeUnavailableError):
            return {"error": error_messages.COMMUNICATION_OUTCOME_COULD_NOT_BE_CONFIRMED, "outcome_unknown": method == "SubmitMessage"}

    install_tools(server, execute)
    sdk = server.streamable_http_app(
        stateless_http=True, json_response=True, max_request_body_size=MAX_REQUEST_BYTES,
        transport_security=TransportSecuritySettings(
            enable_dns_rebinding_protection=True, allowed_hosts=loopback,
            allowed_origins=["https://" + host for host in loopback],
        ),
        auth=AuthSettings(issuer_url=AnyHttpUrl("https://localhost"), resource_server_url=None,
                          required_scopes=["runtime"]),
        token_verifier=RuntimeTokenVerifier(workers),
    )
    sdk.add_middleware(_DependencyFailures)

    @asynccontextmanager
    async def lifespan(_application):
        """Run the mounted SDK's actual session-manager lifespan."""
        async with sdk.router.lifespan_context(sdk):
            yield

    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)

    @app.get("/health/live")
    def live():
        """Report the HTTP listener's liveness only."""
        return JSONResponse({"status": "live"}, headers={"Cache-Control": "no-store"})

    @app.get("/health/ready")
    def ready():
        """Report actual dependencies and listeners without mutating Sessions."""
        status = workers.status()
        return JSONResponse({
            "ready": status.ready, "postgres_ready": status.postgres_ready,
            "redis_ready": status.redis_ready, "interfaces_ready": status.interfaces_ready,
        }, status_code=200 if status.ready else 503,
                            headers={"Cache-Control": "no-store"})

    app.mount("/", sdk)
    return app
