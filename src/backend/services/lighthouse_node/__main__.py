"""Run one independent Node process under explicit Compose control."""

from collections.abc import Mapping
import os

from redis import Redis
from redis.backoff import NoBackoff
from redis.retry import Retry
import uvicorn

from src.backend.domain.errors import messages as error_messages
from src.backend.domain.errors.persistence import PersistenceError
from src.backend.domain.errors.registry import NodeUnavailableError
from src.backend.infrastructure.adapters.node_proof import read_configuration_file, read_service_token
from src.backend.infrastructure.configuration import RuntimeSettings
from src.backend.infrastructure.database.sqlalchemy.session import Database
from src.backend.services.lighthouse_node.composition import NodeWorkers
from src.backend.services.lighthouse_node.grpc_api import grpc_listener
from src.backend.services.lighthouse_node.http_api import make_http_app


class _NodeHTTP(uvicorn.Server):
    """Publish readiness only after TLS HTTP and its SDK lifespan have started."""

    def __init__(self, config: uvicorn.Config, workers: NodeWorkers) -> None:
        """Retain the shared process flags without sharing worker Sessions."""
        super().__init__(config)
        self.workers = workers

    async def startup(self, sockets=None) -> None:
        """Mark actual interfaces ready after successful Uvicorn startup."""
        await super().startup(sockets=sockets)
        if self.started:
            self.workers.set_interfaces_ready(True)

    async def shutdown(self, sockets=None) -> None:
        """Deny new participation before draining the HTTP listener."""
        self.workers.set_interfaces_ready(False)
        await super().shutdown(sockets=sockets)


def _run(environment: Mapping[str, str]) -> None:
    """Resolve private settings, reconcile and run both listeners in one process."""
    settings = RuntimeSettings.from_environment(environment=environment)
    cert_path, key_path, token_path, redis_path = (environment["LIGHTHOUSE_NODE_" + name] for name in (
        "TLS_CERT_FILE", "TLS_KEY_FILE", "SERVICE_TOKEN_FILE", "REDIS_PASSWORD_FILE",
    ))
    certificate, key, token = (read_configuration_file(cert_path, 65_536),
                               read_configuration_file(key_path, 65_536), read_service_token(token_path))
    password = read_configuration_file(redis_path, 258).rstrip(b"\r\n").decode("ascii")
    if not 32 <= len(password) <= 256 or not password.isalnum():
        raise ValueError(error_messages.INVALID_REDIS_CREDENTIAL)
    bind = environment.get("LIGHTHOUSE_NODE_BIND", "127.0.0.1")
    if bind not in ("127.0.0.1", "0.0.0.0"):
        raise ValueError(error_messages.INVALID_NODE_BIND)
    grpc_port, http_port = (int(environment.get("LIGHTHOUSE_NODE_" + name, default)) for name, default in (
        ("GRPC_PORT", "50052"), ("HTTP_PORT", "8001"),
    ))
    if not (1 <= grpc_port <= 65535 and 1 <= http_port <= 65535 and grpc_port != http_port):
        raise ValueError(error_messages.INVALID_NODE_LISTENER_PORTS)
    client = Redis(host=environment.get("LIGHTHOUSE_NODE_REDIS_HOST", "redis"),
                   port=int(environment.get("LIGHTHOUSE_NODE_REDIS_PORT", "6379")),
                   password=password, socket_connect_timeout=2, socket_timeout=2,
                   retry=Retry(NoBackoff(), 0), max_connections=16, protocol=2)
    database = Database(settings.database_url)
    try:
        workers = NodeWorkers.discover(database, client)
        workers.reconcile_startup()
        with grpc_listener(workers, f"{bind}:{grpc_port}", certificate=certificate, key=key, token=token):
            config = uvicorn.Config(
                make_http_app(workers), host=bind, port=http_port,
                ssl_certfile=cert_path, ssl_keyfile=key_path, access_log=False, proxy_headers=False,
                timeout_graceful_shutdown=5, limit_concurrency=32, workers=1,
            )
            try:
                server = _NodeHTTP(config, workers)
                server.run()
                if not server.started:
                    raise NodeUnavailableError(error_messages.NODE_HTTP_LISTENER_DID_NOT_START)
            finally:
                workers.set_interfaces_ready(False)
    finally:
        client.close()
        database.dispose()


def main() -> None:
    """Run the explicit Node composition and report startup failures without secrets."""
    try:
        _run(os.environ)
    except (KeyError, ValueError, OSError, PersistenceError, NodeUnavailableError, RuntimeError):
        raise SystemExit(error_messages.LIGHTHOUSE_NODE_STARTUP_FAILED) from None


if __name__ == "__main__":
    main()
