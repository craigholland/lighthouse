"""Read-only HTTP boundary with same-thread, request-scoped SQLite ownership."""

import sqlite3
from collections.abc import Callable
from contextlib import closing
from pathlib import Path
from typing import TypeVar
from uuid import UUID

from fastapi import FastAPI, HTTPException, Response
from fastapi.middleware.cors import CORSMiddleware
from starlette.middleware.trustedhost import TrustedHostMiddleware

from ...infrastructure.adapters.sqlite.sqlite_adapter import SQLiteAdapter
from ...infrastructure.database.project_db import ProjectDB
from ..models.project import ProjectModel
from ..project_service import ProjectService

Result = TypeVar("Result")


def create_app(database_path: str | Path) -> FastAPI:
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
        allow_methods=["GET"],
        allow_headers=["Accept"],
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

    return app
