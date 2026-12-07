"""Compose the native desktop workflows and a health-only HTTP app.

This outer FastAPI boundary selects concrete storage; domain and application
services do not depend on its transport or PostgreSQL composition details.
"""

from contextlib import asynccontextmanager
import logging
from types import SimpleNamespace

from fastapi import FastAPI, HTTPException, Response
from starlette.middleware.trustedhost import TrustedHostMiddleware

from src.backend.domain.errors import messages as error_messages
from src.backend.domain.errors.persistence import PersistenceError
from src.backend.infrastructure.configuration import RuntimeSettings
from src.backend.infrastructure.database.sqlalchemy.session import Database
from src.backend.services.repo_account_registration import RepoAccountRegistrationService
from src.backend.services.account_authorization import AccountAuthorizationService
from src.backend.services.github_authorization import GithubAuthorizationService
from src.backend.infrastructure.adapters.github.github_authorization import GithubAuthorization
from src.backend.infrastructure.adapters.github.encrypted_file_credentials import EncryptedFileCredentialStore
from src.backend.services.project_registration import ProjectRegistrationService
from src.backend.services.repository_discovery import RepositoryDiscoveryService

def create_app(database_url: str | None = None, *, settings: RuntimeSettings | None = None, authorization: GithubAuthorizationService | None = None, registration: RepoAccountRegistrationService | None = None, account_authorization: AccountAuthorizationService | None = None, discovery: RepositoryDiscoveryService | None = None) -> FastAPI:
    """Compose native workflows and narrow health without provisioning schemas.

    Args:
        database_url: Explicit PostgreSQL/Psycopg URL, never used as a credential-store namespace.
        settings: Outer-boundary configuration; environment is resolved once if absent.
        authorization: Explicit device-attempt workflow for an injected test graph.
        registration: Explicit persistent Save workflow for that same graph.
        account_authorization: Explicit current-verification workflow for that graph.
        discovery: Explicit repository workflow using that graph's provider/verifier.
            Supply all four or none; defaults construct approved production capabilities.

    Returns:
        App with three health GETs, native workflow state, local Host protection,
        and generated HTTP API docs disabled.

    Each synchronous request owns a Session on its worker. Services define short
    transaction scopes, including joined atomic writes. Missing migrations/storage
    fail visibly; requests never provision, seed or select another database.
    """
    if settings is not None and database_url is not None:
        raise ValueError(error_messages.SUPPLY_SETTINGS_OR_A_DATABASE_URL_NOT_BOTH)
    settings = settings or RuntimeSettings.from_environment(database_url=database_url)
    database = Database(settings.database_url)
    credential_probe = None
    if authorization is None and registration is None and account_authorization is None and discovery is None:
        provider = None
        client_id, slug = settings.github_client_id, settings.github_app_slug
        if client_id and slug:
            try:
                provider = GithubAuthorization(client_id, slug)
            except ValueError:
                pass
        credentials = EncryptedFileCredentialStore(settings.credential_store)
        credential_probe = credentials.refresh_availability
        authorization = GithubAuthorizationService(provider, credentials)
        registration = RepoAccountRegistrationService(authorization, credentials)
        account_authorization = AccountAuthorizationService(provider, credentials)
        discovery = RepositoryDiscoveryService(account_authorization, provider)
    elif authorization is None or registration is None or account_authorization is None or discovery is None:
        raise ValueError(error_messages.SUPPLY_THE_COMPLETE_EXPLICIT_AUTHORIZATION_WORKFLOW_GRAPH)
    @asynccontextmanager
    async def lifespan(app):
        """Dispose this application's engine on shutdown; startup never migrates."""
        logging.getLogger("uvicorn.error").info("Lighthouse environment: %s", settings.environment_name)
        try:
            yield
        finally:
            database.dispose()

    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
    app.state.database = database
    project_registration = ProjectRegistrationService(discovery, account_authorization)
    app.state.desktop_workflow = SimpleNamespace(
        authorization=authorization, registration=registration,
        account_authorization=account_authorization, discovery=discovery,
        project_registration=project_registration, credential_probe=credential_probe,
    )

    @app.get("/health/credentials")
    def credential_readiness(response: Response):
        """Report protected-store capability independently of DB/GitHub health.

        The bounded synchronous probe runs on this route's worker without a DB
        connection. No identity, paths, policy, stored values or provider claims
        are returned. Metadata and process/database readiness are unaffected.
        """
        response.headers["Cache-Control"] = "no-store"
        if credential_probe:
            credential_probe()
        if not authorization.protected_storage_available:
            raise HTTPException(503, error_messages.PROTECTED_CREDENTIAL_CAPABILITY_IS_UNAVAILABLE,
                                headers={"Cache-Control": "no-store"})
        return {"status": "available"}

    @app.get("/health/live")
    def liveness(response: Response):
        """Report process responsiveness without database/provider/credential-store access."""
        response.headers["Cache-Control"] = "no-store"
        return {"status": "alive"}

    @app.get("/health/ready")
    def readiness(response: Response):
        """Require reachable PostgreSQL 17 and the exact reviewed Alembic head.

        No persistent state changes or GitHub credential-health claims. SQLAlchemy
        connect/pool/query limits bound database work; failures remain sanitized.
        """
        response.headers["Cache-Control"] = "no-store"
        try:
            with database.open():
                pass
        except (PersistenceError, ValueError, OSError):
            raise HTTPException(503, error_messages.BACKEND_DATABASE_IS_NOT_READY, headers={"Cache-Control": "no-store"}) from None
        return {"status": "ready"}
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])
    return app
