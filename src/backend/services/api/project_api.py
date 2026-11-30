"""Compose strict metadata reads and the separately guarded registration workflow.

This outer FastAPI boundary selects concrete storage; domain and application
services do not depend on its HTTP or SQLite composition details.
"""

import sqlite3
import os
from collections.abc import Callable
from contextlib import closing
from pathlib import Path
from typing import TypeVar
from uuid import UUID

from fastapi import FastAPI, HTTPException, Response
from fastapi.middleware.cors import CORSMiddleware
from starlette.middleware.trustedhost import TrustedHostMiddleware

from src.backend.infrastructure.adapters.sqlite.sqlite_adapter import SQLiteAdapter
from src.backend.infrastructure.database.project_db import ProjectDB
from src.backend.infrastructure.database.repo_account_db import RepoAccountDB
from src.backend.services.models.project import ProjectModel
from src.backend.services.models.repo_account import RepoAccountModel
from src.backend.services.project_service import ProjectService
from src.backend.services.repo_account_service import RepoAccountService
from src.backend.services.repo_account_registration import RepoAccountRegistrationService
from src.backend.services.account_authorization import AccountAuthorizationService
from src.backend.services.github_authorization import GithubAuthorizationService
from src.backend.infrastructure.adapters.github.github_authorization import GithubAuthorization
from src.backend.infrastructure.adapters.github.windows_credentials import WindowsCredentialStore
from src.backend.services.api.github_api import configure_github
from src.backend.services.api.project_registration_api import configure_project_registration
from src.backend.services.project_registration import ProjectRegistrationService
from src.backend.services.repository_discovery import RepositoryDiscoveryService

Result = TypeVar("Result")


def create_app(database_path: str | Path, *, authorization: GithubAuthorizationService | None = None, registration: RepoAccountRegistrationService | None = None, account_authorization: AccountAuthorizationService | None = None, discovery: RepositoryDiscoveryService | None = None) -> FastAPI:
    """Compose a loopback FastAPI app for one explicit database without opening it.

    Args:
        database_path: Selected existing SQLite file, resolved for later requests.
        authorization: Explicit device-attempt workflow for an injected test graph.
        registration: Explicit persistent Save workflow for that same graph.
        account_authorization: Explicit current-verification workflow for that graph.
        discovery: Explicit repository workflow using that graph's provider/verifier.
            Supply all four or none; defaults construct approved production capabilities.

    Returns:
        App with four read-only metadata routes, protected registration routes,
        host/CORS restrictions and generated API docs disabled.

    Each synchronous metadata route opens, uses and closes read-only SQLite on its
    own worker thread. Missing schema/files fail visibly; reads do not provision,
    seed or substitute another database. App construction does no provider calls.
    """
    database = Path(database_path).resolve()
    if authorization is None and registration is None and account_authorization is None and discovery is None:
        provider = None
        client_id, slug = os.getenv("LIGHTHOUSE_GITHUB_APP_CLIENT_ID", ""), os.getenv("LIGHTHOUSE_GITHUB_APP_SLUG", "")
        if client_id and slug:
            try:
                provider = GithubAuthorization(client_id, slug)
            except ValueError:
                pass
        credentials = WindowsCredentialStore(str(database))
        authorization = GithubAuthorizationService(provider, credentials)
        registration = RepoAccountRegistrationService(authorization, credentials)
        account_authorization = AccountAuthorizationService(provider, credentials)
        discovery = RepositoryDiscoveryService(account_authorization, provider)
    elif authorization is None or registration is None or account_authorization is None or discovery is None:
        raise ValueError("Supply the complete explicit authorization workflow graph")
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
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
        """Run a Project query with same-worker read-only connection ownership.

        Storage/model failures become a sanitized 503 without paths or raw exceptions.
        Opening and closing remain inside this call, including failed composition.
        """
        try:
            with closing(SQLiteAdapter(database, read_only=True)) as adapter:
                repository = ProjectDB(adapter=adapter, initialize_schema=False)
                return operation(ProjectService(repository=repository))
        except (sqlite3.Error, ValueError, OSError):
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
        """Run an account query using one worker-owned strict read-only connection.

        No schema initialization or authorization health inference occurs. Storage or
        stored-model failures translate to a sanitized 503 and resources are closed.
        """
        try:
            with closing(SQLiteAdapter(database, read_only=True)) as adapter:
                repository = RepoAccountDB(adapter=adapter, initialize_schema=False)
                return operation(RepoAccountService(repository=repository))
        except (sqlite3.Error, ValueError, OSError):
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

    configure_github(app, database, authorization=authorization, registration=registration, account_authorization=account_authorization)
    configure_project_registration(app, database, discovery=discovery, registration=ProjectRegistrationService(discovery, account_authorization))
    return app
