"""Build the separate Runtime ASGI route surface without serving or provisioning it."""

from fastapi import FastAPI, Request
from starlette.responses import JSONResponse

from src.backend.domain.errors.persistence import PersistenceError
from src.backend.infrastructure.database.sqlalchemy.session import Database
from src.backend.services.api.runtime_session_api import RuntimeSessionHttp
from src.backend.services.contracts.owner_control import OwnerControlReader

_HEALTH = {"Cache-Control":"no-store", "X-Content-Type-Options":"nosniff"}


def create_runtime_app(database: Database, control: OwnerControlReader, origin: str) -> FastAPI:
    """Compose only Runtime operations and safe health; never expose Owner routes."""
    app = FastAPI(openapi_url=None,docs_url=None,redoc_url=None,redirect_slashes=False)
    sessions = RuntimeSessionHttp(database,control,origin)

    def live(request: Request) -> JSONResponse:
        """Return only process liveness on the exact documented raw target."""
        if request.scope.get("raw_path") != b"/health/live" or request.scope.get("query_string"):
            return JSONResponse({"code":"runtime_route_not_found"},status_code=404,headers=_HEALTH)
        return JSONResponse({"status":"live"},headers=_HEALTH)

    def ready(request: Request) -> JSONResponse:
        """Check only PostgreSQL connection and migration readiness."""
        if request.scope.get("raw_path") != b"/health/ready" or request.scope.get("query_string"):
            return JSONResponse({"code":"runtime_route_not_found"},status_code=404,headers=_HEALTH)
        try:
            with database.open():
                pass
        except PersistenceError:
            return JSONResponse({"status":"unavailable"},status_code=503,headers=_HEALTH)
        return JSONResponse({"status":"ready"},headers=_HEALTH)

    app.add_api_route("/health/live",live,methods=["GET"])
    app.add_api_route("/health/ready",ready,methods=["GET"])
    for path in ("/runtime/v1/challenges","/runtime/v1/enrollments","/runtime/v1/enrollments/complete",
                 "/runtime/v1/sessions",
                 "/runtime/v1/sessions/inspect","/runtime/v1/operations/recover",
                 "/runtime/v1/heartbeats","/runtime/v1/heartbeats/recover"):
        app.add_api_route(path,sessions.dispatch,methods=["POST"])
    return app
