"""Deliver protected repository discovery and freshly verified Project registration."""

import sqlite3
from contextlib import closing
from pathlib import Path
from uuid import UUID

from fastapi import FastAPI
from fastapi.responses import JSONResponse
from pydantic import Field, field_validator

from src.backend.domain.errors.github import CredentialError, FlowError, ProviderError
from src.backend.domain.errors.project import DuplicateRepositoryError, ProjectRepoAccountNotFoundError
from src.backend.infrastructure.adapters.sqlite.sqlite_adapter import SQLiteAdapter
from src.backend.infrastructure.database.github_authorization_db import GithubAuthorizationDB
from src.backend.infrastructure.database.project_db import ProjectDB
from src.backend.infrastructure.database.repo_account_db import RepoAccountDB
from src.backend.services.api.github_api import EmptyRequest
from src.backend.services.models.project import ProjectUpdate
from src.backend.services.models.repository import ProjectRegistration
from src.backend.services.project_registration import ProjectRegistrationService
from src.backend.services.project_service import ProjectService
from src.backend.services.repo_account_service import RepoAccountService
from src.backend.services.repository_discovery import RepositoryDiscoveryService


class ProjectRegistrationRequest(ProjectUpdate):
    """Accept only account UUID, decimal-string repository ID and descriptive fields.

    No browser-supplied GitHub full name, owner evidence or credential is accepted.
    Decimal transport never passes an external identity through a floating number.
    """

    repo_account_uid: UUID
    github_repository_id: str = Field(strict=True, pattern=r"^[1-9][0-9]{0,18}$")

    @field_validator("github_repository_id")
    @classmethod
    def validate_repository_id(cls, value: str) -> str:
        """Reject decimal IDs above the approved positive signed-64-bit maximum."""
        if int(value) > 2**63 - 1:
            raise ValueError("Repository identity exceeds signed-64-bit range")
        return value


def configure_project_registration(app: FastAPI, database: Path, *, discovery: RepositoryDiscoveryService, registration: ProjectRegistrationService) -> None:
    """Attach routes behind the shared method-aware Origin/CSRF/body boundary.

    Args:
        app: Existing outer application with GithubRequestBoundary installed.
        database: Explicit existing database; never provisioned on requests.
        discovery: Explicit reusable authorized repository observer.
        registration: Explicit fresh-eligibility registration workflow.

    Each synchronous operation opens/uses/closes one writable existing-only SQLite
    adapter on its worker because discovery can refresh retained credentials. No
    connection transaction spans provider calls or the protected credential store.
    """
    def call(operation):
        """Compose request-owned capabilities and translate curated failure vocabulary.

        A storage failure can follow commit: report unconfirmed creation, never infer
        success from a matching repository row or automatically repeat the write.
        """
        try:
            with closing(SQLiteAdapter(database, existing_only=True)) as adapter:
                accounts = RepoAccountService(RepoAccountDB(adapter, initialize_schema=False))
                bindings = GithubAuthorizationDB(adapter, initialize_schema=False)
                projects = ProjectService(ProjectDB(adapter, initialize_schema=False))
                return operation(accounts, bindings, projects)
        except DuplicateRepositoryError:
            return JSONResponse({"code": "duplicate_repository", "detail": "This GitHub repository is already registered as a Project."}, status_code=409)
        except ProjectRepoAccountNotFoundError:
            return JSONResponse({"code": "account_not_found", "detail": "Repo Account not found."}, status_code=404)
        except FlowError as error:
            outcomes = {
                "account_not_found": (404, "Repo Account not found."),
                "authorization_missing": (409, "Connect GitHub for this Repo Account first."),
                "reconnect": (409, "GitHub authorization changed or requires reconnection."),
                "unconfigured": (409, "Configure the Lighthouse GitHub App first."),
                "credential_store": (503, "Protected credential storage is unavailable."),
                "repository_inaccessible": (404, "Repository is not accessible through this Repo Account."),
                "repository_archived": (409, "Archived repositories cannot be registered."),
            }
            status, detail = outcomes.get(error.code, (409, "GitHub authorization requires attention."))
            code = error.code if error.code in outcomes else "authorization_unusable"
            return JSONResponse({"code": code, "detail": detail}, status_code=status)
        except ProviderError as error:
            if error.kind in ("revoked", "denied", "configuration"):
                return JSONResponse({"code": "authorization_unusable", "detail": "GitHub access could not be verified. Check App setup or reconnect."}, status_code=409)
            if error.kind == "rate_limited":
                delay = max(1, min(error.retry_after, 2**31 - 1))
                return JSONResponse({"code": "provider_rate_limited", "detail": "GitHub is rate limited. Wait before retrying."}, status_code=503, headers={"Retry-After": str(delay)})
            code = "provider_invalid_response" if error.kind == "invalid_response" else "provider_unavailable"
            return JSONResponse({"code": code, "detail": "GitHub repository access could not be confirmed. Try again after the provider recovers."}, status_code=503)
        except CredentialError:
            return JSONResponse({"code": "credential_storage_unavailable", "detail": "Protected credential storage failed. No plaintext fallback was used."}, status_code=503)
        except (sqlite3.Error, ValueError, OSError, LookupError):
            return JSONResponse({"code": "storage_unavailable", "detail": "Project storage is unavailable or invalid. Creation was not confirmed; check Projects after recovery before retrying."}, status_code=503)

    @app.post("/api/repo-accounts/{repo_account_uid}/repositories")
    def discover_repositories(repo_account_uid: UUID, body: EmptyRequest):
        """Return complete eligible selections; POST is protected because refresh may write."""
        return call(lambda accounts, bindings, projects: {"repositories": [row.model_dump(mode="json") for row in discovery.discover(repo_account_uid, accounts, bindings, projects)]})

    @app.post("/api/projects", status_code=201)
    def register_project(body: ProjectRegistrationRequest):
        """Re-fetch current eligibility and return the persisted six-field Project output."""
        project = ProjectRegistration(repo_account_uid=body.repo_account_uid, github_repository_id=int(body.github_repository_id), name=body.name, description=body.description)
        return call(lambda accounts, bindings, projects: registration.register(project, accounts, bindings, projects).model_dump(mode="json"))
