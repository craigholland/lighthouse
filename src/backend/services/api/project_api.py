"""Read-only Project/account queries plus separately guarded GitHub registration."""

import sqlite3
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
from src.backend.services.api.github_api import configure_github

Result = TypeVar("Result")


def create_app(database_path: str | Path, *, registration: RepoAccountRegistrationService | None = None) -> FastAPI:
    """Configure an existing database; never open it or initialize it at import."""
    database = Path(database_path).resolve()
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
        try:
            with closing(SQLiteAdapter(database, read_only=True)) as adapter:
                repository = ProjectDB(adapter=adapter, initialize_schema=False)
                return operation(ProjectService(repository=repository))
        except (sqlite3.Error, ValueError, OSError):
            raise HTTPException(503, "Project database is unavailable or invalid.") from None

    @app.get("/api/projects", response_model=tuple[ProjectModel, ...])
    def list_projects(response: Response) -> tuple[ProjectModel, ...]:
        response.headers["Cache-Control"] = "no-store"
        return query(lambda service: service.list())

    @app.get("/api/projects/{project_id}", response_model=ProjectModel)
    def get_project(project_id: UUID, response: Response) -> ProjectModel:
        response.headers["Cache-Control"] = "no-store"
        project = query(lambda service: service.get(project_id))
        if project is None:
            raise HTTPException(404, "Project not found.")
        return project

    def query_accounts(operation: Callable[[RepoAccountService], Result]) -> Result:
        try:
            with closing(SQLiteAdapter(database, read_only=True)) as adapter:
                repository = RepoAccountDB(adapter=adapter, initialize_schema=False)
                return operation(RepoAccountService(repository=repository))
        except (sqlite3.Error, ValueError, OSError):
            raise HTTPException(503, "Repo Account database is unavailable or invalid.") from None

    @app.get("/api/repo-accounts", response_model=tuple[RepoAccountModel, ...])
    def list_repo_accounts(response: Response) -> tuple[RepoAccountModel, ...]:
        response.headers["Cache-Control"] = "no-store"
        return query_accounts(lambda service: service.list())

    @app.get("/api/repo-accounts/{account_id}", response_model=RepoAccountModel)
    def get_repo_account(account_id: UUID, response: Response) -> RepoAccountModel:
        response.headers["Cache-Control"] = "no-store"
        account = query_accounts(lambda service: service.get(account_id))
        if account is None:
            raise HTTPException(404, "Repo Account not found.")
        return account

    configure_github(app, database, registration)
    return app
