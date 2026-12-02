"""Measure actual database identity and read the singleton installation guard."""

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from src.backend.domain.owner_security import DatabaseIdentity, InstallationSecurity, SecurityMode
from src.backend.infrastructure.database.models.owner_security_record import InstallationSecurityRecord
from src.backend.infrastructure.database.repositories._operations import operation


class OwnerSecurityRepository:
    """Share the caller's Session without starting or committing transactions."""

    def __init__(self, session: Session) -> None:
        """Bind this adapter to the request's worker-local Session."""
        self._session = session

    def current_database(self) -> DatabaseIdentity:
        """Read actual identities instead of trusting a restored row or client input."""
        with operation(self._session):
            system_identifier, database_oid = self._session.execute(text("""
                SELECT pg_control.system_identifier, db.oid::bigint
                FROM pg_catalog.pg_control_system() AS pg_control
                CROSS JOIN pg_catalog.pg_database AS db
                WHERE db.datname = pg_catalog.current_database()
            """)).one()
            return DatabaseIdentity(system_identifier % 2**64, database_oid)

    def read(self, *, lock_for_admission: bool = False) -> InstallationSecurity | None:
        """Lock the gate for final writes or take a nonlocking read for metadata.

        The shared row lock conflicts with an installation transition's UPDATE.
        Callers may not use the locking option in a read-only transaction.
        """
        with operation(self._session):
            table = InstallationSecurityRecord
            query = select(table.uid, table.owner_uid, table.authority_epoch, table.mode)
            if lock_for_admission:
                query = query.with_for_update(read=True)
            row = self._session.execute(query).one_or_none()
            if row is None:
                return None
            return InstallationSecurity(
                row.uid, row.owner_uid, row.authority_epoch, SecurityMode(row.mode),
                self.current_database(),
            )
