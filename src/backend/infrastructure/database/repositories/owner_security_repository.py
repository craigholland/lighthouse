"""Measure actual database identity and read the singleton installation guard."""

from uuid import UUID

from sqlalchemy import insert, select, text, update
from sqlalchemy.orm import Session

from src.backend.domain.errors.owner_security import OwnerRecoveryRequiredError
from src.backend.domain.owner_security import DatabaseIdentity, InstallationSecurity, SecurityMode
from src.backend.infrastructure.database.models.owner_security_record import InstallationSecurityRecord, OwnerRecord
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
        return self._read(shared=lock_for_admission, exclusive=False)

    def read_for_transition(self) -> InstallationSecurity | None:
        """Take the exclusive installation lock before a security transition."""
        return self._read(shared=False, exclusive=True)

    def admit_recovery(self, installation_uid: UUID) -> None:
        """Advance the guarded DB mode without changing its current authority epoch."""
        table = InstallationSecurityRecord
        with operation(self._session):
            updated = self._session.scalar(update(table).where(
                table.uid == installation_uid,
                table.mode.in_((SecurityMode.READY.value, SecurityMode.RECOVERY_REQUIRED.value)),
            ).values(mode=SecurityMode.RECOVERY_PENDING.value).returning(table.uid))
            if updated is None:
                raise OwnerRecoveryRequiredError()

    def activate(self, installation_uid: UUID, owner_uid: UUID, next_epoch: int,
                 *, mode: SecurityMode) -> None:
        """Install the first identity or advance an existing fenced recovery guard."""
        table = InstallationSecurityRecord
        with operation(self._session):
            if mode is SecurityMode.BOOTSTRAP_PENDING and next_epoch == 1:
                self._session.execute(insert(OwnerRecord).values(uid=owner_uid))
                self._session.execute(insert(table).values(
                    uid=installation_uid, owner_uid=owner_uid, authority_epoch=next_epoch, mode=SecurityMode.READY.value,
                ))
                return
            if mode is not SecurityMode.RECOVERY_PENDING:
                raise OwnerRecoveryRequiredError()
            changed = self._session.scalar(update(table).where(
                table.uid == installation_uid, table.owner_uid == owner_uid,
                table.mode == mode.value, table.authority_epoch < next_epoch,
            ).values(mode=SecurityMode.READY.value, authority_epoch=next_epoch).returning(table.uid))
            if changed is None:
                raise OwnerRecoveryRequiredError()

    def latch_restore(self, installation_uid: UUID, epoch: int) -> None:
        """Make the guarded database durably non-ready without advancing its epoch."""
        table = InstallationSecurityRecord
        with operation(self._session):
            changed = self._session.scalar(update(table).where(
                table.uid == installation_uid, table.authority_epoch == epoch,
                table.mode == SecurityMode.READY.value,
            ).values(mode=SecurityMode.RECOVERY_REQUIRED.value).returning(table.uid))
            if changed is None:
                raise OwnerRecoveryRequiredError()

    def hold_abandoned_recovery(self, installation_uid: UUID) -> None:
        """Keep a known abandoned recovery held, never roll back to ready."""
        table = InstallationSecurityRecord
        with operation(self._session):
            changed = self._session.scalar(update(table).where(
                table.uid == installation_uid, table.mode == SecurityMode.RECOVERY_PENDING.value,
            ).values(mode=SecurityMode.RECOVERY_REQUIRED.value).returning(table.uid))
            if changed is None:
                raise OwnerRecoveryRequiredError()

    def _read(self, *, shared: bool, exclusive: bool) -> InstallationSecurity | None:
        """Map the guard and actual database identity under its requested lock."""
        with operation(self._session):
            table = InstallationSecurityRecord
            query = select(table.uid, table.owner_uid, table.authority_epoch, table.mode)
            if shared or exclusive:
                query = query.with_for_update(read=shared)
            row = self._session.execute(query).one_or_none()
            if row is None:
                return None
            return InstallationSecurity(
                row.uid, row.owner_uid, row.authority_epoch, SecurityMode(row.mode),
                self.current_database(),
            )
