"""Compose request-owned PostgreSQL repositories and explicit transaction capability."""

from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import text
from sqlalchemy.engine import URL
from sqlalchemy.orm import Session, sessionmaker

from src.backend.domain.errors.persistence import PersistenceError
from src.backend.infrastructure.database.repositories.authorization_binding_repository import AuthorizationBindingRepository
from src.backend.infrastructure.database.repositories.owner_audit_repository import OwnerAuditRepository
from src.backend.infrastructure.database.repositories.owner_ceremony_repository import OwnerCeremonyRepository
from src.backend.infrastructure.database.repositories.owner_grant_repository import OwnerGrantRepository
from src.backend.infrastructure.database.repositories.owner_operator_repository import OwnerOperatorRepository
from src.backend.infrastructure.database.repositories.owner_security_repository import OwnerSecurityRepository
from src.backend.infrastructure.database.repositories.owner_session_repository import OwnerSessionRepository
from src.backend.infrastructure.database.repositories.project_repository import ProjectRepository
from src.backend.infrastructure.database.repositories.repo_account_repository import RepoAccountRepository
from src.backend.infrastructure.database.repositories.registry_repository import SqlRegistryRepository
from src.backend.infrastructure.database.repositories.runtime_enrollment import SqlRuntimeEnrollmentStore
from src.backend.infrastructure.database.repositories.runtime_metadata_store import SqlRuntimeMetadataStore
from src.backend.infrastructure.database.repositories.runtime_integration import SqlRuntimeIntegrationStore
from src.backend.infrastructure.database.repositories.runtime_presence import SqlRuntimePresenceStore
from src.backend.infrastructure.database.repositories.runtime_observations import SqlRuntimeObservations
from src.backend.infrastructure.database.repositories.runtime_participation import SqlRuntimeParticipation
from src.backend.infrastructure.database.repositories.runtime_capabilities import SqlCapabilityManifests
from src.backend.infrastructure.database.repositories.runtime_presence_issuance import SqlRuntimePresenceIssuanceStore
from src.backend.infrastructure.database.repositories.runtime_sessions import SqlRuntimeSessionStore
from src.backend.infrastructure.database.repositories.runtime_trust_store import SqlRuntimeTrustStore
from src.backend.infrastructure.database.sqlalchemy.engine import build_engine
from src.backend.infrastructure.database.sqlalchemy.transaction import SessionTransactions


@dataclass(frozen=True, slots=True)
class RepositoryScope:
    """Outer-boundary wiring; concrete types never enter application signatures."""

    transactions: SessionTransactions
    projects: ProjectRepository
    accounts: RepoAccountRepository
    bindings: AuthorizationBindingRepository
    owner_security: OwnerSecurityRepository
    owner_audit: OwnerAuditRepository
    owner_sessions: OwnerSessionRepository
    owner_ceremonies: OwnerCeremonyRepository
    owner_grants: OwnerGrantRepository
    owner_operator: OwnerOperatorRepository
    registry: SqlRegistryRepository
    runtime_sessions: SqlRuntimeSessionStore
    runtime_enrollment: SqlRuntimeEnrollmentStore
    runtime_trust: SqlRuntimeTrustStore
    runtime_metadata: SqlRuntimeMetadataStore
    runtime_integrations: SqlRuntimeIntegrationStore
    runtime_presence: SqlRuntimePresenceStore
    runtime_presence_issuance: SqlRuntimePresenceIssuanceStore
    runtime_observations: SqlRuntimeObservations
    runtime_participation: SqlRuntimeParticipation
    runtime_capabilities: SqlCapabilityManifests


class Database:
    """Own a lazy engine and create one explicitly wired Session per workflow.

    Construction reads migration metadata but opens no database connection. Alembic
    alone creates schemas. Each open checks PostgreSQL major/schema revision in a
    short transaction before delivering capabilities; unavailable schema is failure.
    """

    def __init__(self, database_url: str | URL):
        """Configure a PostgreSQL engine and factory without connecting or provisioning."""
        self.engine = build_engine(database_url)
        self._sessions = sessionmaker(bind=self.engine, autobegin=False, expire_on_commit=False)
        root = Path(__file__).resolve().parents[5]
        config = Config(str(root / "alembic.ini"))
        self._revision = ScriptDirectory.from_config(config).get_current_head()

    @contextmanager
    def open(self):
        """Yield worker-local capabilities after validating the existing migrated database.

        No transaction spans the yielded workflow itself. Services explicitly enter
        short scopes and therefore release connections before external operations.
        Request cleanup also closes the Session if service logic fails unexpectedly.
        """
        session: Session = self._sessions()
        transactions = SessionTransactions(session)
        try:
            with transactions.transaction(read_only=True):
                if int(session.scalar(text("SHOW server_version_num"))) // 10000 != 17:
                    raise PersistenceError()
                revisions = tuple(session.scalars(text("SELECT version_num FROM public.alembic_version")))
                if revisions != (self._revision,):
                    raise PersistenceError()
            runtime_presence = SqlRuntimePresenceStore(session)
            runtime_integrations = SqlRuntimeIntegrationStore(session)
            yield RepositoryScope(
                transactions, ProjectRepository(session), RepoAccountRepository(session),
                AuthorizationBindingRepository(session), OwnerSecurityRepository(session),
                OwnerAuditRepository(session), OwnerSessionRepository(session),
                OwnerCeremonyRepository(session), OwnerGrantRepository(session),
                OwnerOperatorRepository(session), SqlRegistryRepository(session), SqlRuntimeSessionStore(session, runtime_presence, runtime_integrations),
                SqlRuntimeEnrollmentStore(session), SqlRuntimeTrustStore(session), SqlRuntimeMetadataStore(session),
                runtime_integrations, runtime_presence, SqlRuntimePresenceIssuanceStore(session), SqlRuntimeObservations(session), SqlRuntimeParticipation(session),
                SqlCapabilityManifests(session),
            )
        finally:
            transactions.close()

    def dispose(self) -> None:
        """Release pooled connections at application shutdown; no schema/data changes."""
        self.engine.dispose()
