"""Compose strict metadata reads and the separately guarded registration workflow.

This outer FastAPI boundary selects concrete storage; domain and application
services do not depend on its HTTP or PostgreSQL composition details.
"""

from collections.abc import Callable
from contextlib import asynccontextmanager
import logging
from types import SimpleNamespace
from typing import TypeVar
from uuid import UUID

from fastapi import FastAPI, HTTPException, Response
from fastapi.middleware.cors import CORSMiddleware
from starlette.middleware.trustedhost import TrustedHostMiddleware

from src.backend.domain.errors.persistence import PersistenceError
from src.backend.infrastructure.configuration import RuntimeSettings
from src.backend.infrastructure.database.sqlalchemy.session import Database
from src.backend.services.models.project import ProjectModel
from src.backend.services.models.repo_account import RepoAccountModel
from src.backend.services.project_service import ProjectService
from src.backend.services.repo_account_service import RepoAccountService
from src.backend.services.repo_account_registration import RepoAccountRegistrationService
from src.backend.services.account_authorization import AccountAuthorizationService
from src.backend.services.github_authorization import GithubAuthorizationService
from src.backend.infrastructure.adapters.github.github_authorization import GithubAuthorization
from src.backend.infrastructure.adapters.github.encrypted_file_credentials import EncryptedFileCredentialStore
from src.backend.services.api.github_api import configure_github
from src.backend.services.api.project_registration_api import configure_project_registration
from src.backend.services.project_registration import ProjectRegistrationService
from src.backend.services.repository_discovery import RepositoryDiscoveryService

Result = TypeVar("Result")


def create_app(database_url: str | None = None, *, settings: RuntimeSettings | None = None, authorization: GithubAuthorizationService | None = None, registration: RepoAccountRegistrationService | None = None, account_authorization: AccountAuthorizationService | None = None, discovery: RepositoryDiscoveryService | None = None) -> FastAPI:
    """Compose a loopback PostgreSQL API without connecting or provisioning schemas.

    Args:
        database_url: Explicit PostgreSQL/Psycopg URL, never used as a credential-store namespace.
        settings: Outer-boundary configuration; environment is resolved once if absent.
        authorization: Explicit device-attempt workflow for an injected test graph.
        registration: Explicit persistent Save workflow for that same graph.
        account_authorization: Explicit current-verification workflow for that graph.
        discovery: Explicit repository workflow using that graph's provider/verifier.
            Supply all four or none; defaults construct approved production capabilities.

    Returns:
        App with four read-only metadata routes, protected registration routes,
        host/CORS restrictions and generated API docs disabled.

    Each synchronous request owns a Session on its worker. Services define short
    transaction scopes, including joined atomic writes. Missing migrations/storage
    fail visibly; requests never provision, seed or select another database.
    """
    if settings is not None and database_url is not None:
        raise ValueError("Supply settings or a database URL, not both")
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
        raise ValueError("Supply the complete explicit authorization workflow graph")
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
            raise HTTPException(503, "Protected credential capability is unavailable",
                                headers={"Cache-Control": "no-store"})
        return {"status": "available"}

    @app.get("/health/live")
    def liveness(response: Response):
        """Report process responsiveness without database/provider/vault access."""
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
            raise HTTPException(503, "Backend database is not ready", headers={"Cache-Control": "no-store"}) from None
        return {"status": "ready"}
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[
            "http://127.0.0.1:1420", "http://localhost:1420",
            "http://tauri.localhost", "tauri://localhost",
        ],
        allow_methods=["GET", "POST"],
        allow_headers=["Accept", "Content-Type", "X-Lighthouse-CSRF"],
    )

    def query(operation: Callable[[ProjectService], Result]) -> Result:
        # Called inside each synchronous route, not a yield dependency: opening,
        # querying and closing all run on that route's one worker thread.
        """Run a metadata query through worker-owned service transaction scopes.

        Storage/model failures become a sanitized 503 without paths or raw exceptions.
        Opening and closing remain inside this call, including failed composition.
        """
        try:
            with database.open() as scope:
                return operation(ProjectService(scope.projects, scope.transactions))
        except (PersistenceError, ValueError, OSError):
            raise HTTPException(503, "Project database is unavailable or invalid.") from None

    @app.get("/api/projects", response_model=tuple[ProjectModel, ...])
    def list_projects(response: Response) -> tuple[ProjectModel, ...]:
        """Return existing ProjectModel JSON with no-store semantics; never provision or seed data."""
        response.headers["Cache-Control"] = "no-store"
        return query(lambda service: service.list())

    @app.get("/api/projects/{project_uid}", response_model=ProjectModel)
    def get_project(project_uid: UUID, response: Response) -> ProjectModel:
        """Return one persisted ProjectModel or a 404 for a genuinely missing UUID.

        UUID syntax validation belongs to FastAPI; failed storage is handled separately
        as 503 rather than being presented as absence.
        """
        response.headers["Cache-Control"] = "no-store"
        project = query(lambda service: service.get(project_uid))
        if project is None:
            raise HTTPException(404, "Project not found.")
        return project

    def query_accounts(operation: Callable[[RepoAccountService], Result]) -> Result:
        """Run an account metadata query using explicit worker-owned capabilities.

        No schema initialization or authorization health inference occurs. Storage or
        stored-model failures translate to a sanitized 503 and resources are closed.
        """
        try:
            with database.open() as scope:
                return operation(RepoAccountService(scope.accounts, scope.transactions))
        except (PersistenceError, ValueError, OSError):
            raise HTTPException(503, "Repo Account database is unavailable or invalid.") from None

    @app.get("/api/repo-accounts", response_model=tuple[RepoAccountModel, ...])
    def list_repo_accounts(response: Response) -> tuple[RepoAccountModel, ...]:
        """Return stored account metadata with no-store semantics, without provider or vault operations."""
        response.headers["Cache-Control"] = "no-store"
        return query_accounts(lambda service: service.list())

    @app.get("/api/repo-accounts/{repo_account_uid}", response_model=RepoAccountModel)
    def get_repo_account(repo_account_uid: UUID, response: Response) -> RepoAccountModel:
        """Return one stored account model, or 404 for absence, without checking access.

        The response is metadata only. UUID validation and unavailable/invalid storage
        remain distinct HTTP outcomes.
        """
        response.headers["Cache-Control"] = "no-store"
        account = query_accounts(lambda service: service.get(repo_account_uid))
        if account is None:
            raise HTTPException(404, "Repo Account not found.")
        return account

    configure_github(app, database, authorization=authorization, registration=registration, account_authorization=account_authorization, credential_probe=credential_probe)
    configure_project_registration(app, database, discovery=discovery, registration=project_registration, credential_probe=credential_probe)
    return app
