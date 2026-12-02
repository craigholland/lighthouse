"""Apply Owner Session authority without granting it to a caller-supplied UID."""

import base64
import binascii
from dataclasses import dataclass
from datetime import datetime
from hashlib import sha256
from uuid import UUID, uuid4

from src.backend.domain.errors.owner_security import OwnerAuthorizationError
from src.backend.domain.owner_audit import (
    AuditActor, AuditEntry, AuditEventKind, AuditOutcome, AuditReason, AuditTarget,
)
from src.backend.domain.owner_security import ReadyOwnerControl
from src.backend.domain.owner_session import OwnerSession
from src.backend.services.contracts.owner_audit_repository import OwnerAuditStore
from src.backend.services.contracts.owner_control import OwnerControlReader
from src.backend.services.contracts.owner_security_repository import OwnerSecurityStore
from src.backend.services.contracts.owner_session_repository import OwnerSessionStore
from src.backend.services.contracts.transaction import TransactionManager
from src.backend.services.owner_admission import require_ready_installation


@dataclass(frozen=True, slots=True)
class OwnerPrincipal:
    """Current authority established by a validated Session at database time."""

    owner_uid: UUID
    session_uid: UUID
    authority_epoch: int


def digest_owner_bearer(bearer: str) -> bytes:
    """Validate the exact encoding of a 256-bit bearer and derive its verifier."""
    if len(bearer) != 43 or not bearer.isascii():
        raise OwnerAuthorizationError()
    encoded = bearer.encode("ascii")
    try:
        decoded = base64.b64decode(encoded + b"=", altchars=b"-_", validate=True)
    except (ValueError, binascii.Error):
        raise OwnerAuthorizationError() from None
    if len(decoded) != 32 or base64.urlsafe_b64encode(decoded).rstrip(b"=") != encoded:
        raise OwnerAuthorizationError()
    return sha256(decoded).digest()


class OwnerSessionAuthority:
    """Own short scopes for inspecting, extending and revoking existing sessions."""

    def __init__(
        self, control: OwnerControlReader, security: OwnerSecurityStore,
        sessions: OwnerSessionStore, audit: OwnerAuditStore, transactions: TransactionManager,
    ) -> None:
        """Bind the complete worker-local transaction graph explicitly."""
        self._control = control
        self._security = security
        self._sessions = sessions
        self._audit = audit
        self._transactions = transactions

    def read_control(self) -> ReadyOwnerControl:
        """Read the protected ready view before opening the database scope."""
        return self._control.read_ready()

    def require_in_scope(
        self, control: ReadyOwnerControl, verifier: bytes, *, lock: bool,
    ) -> OwnerPrincipal:
        """Validate in a caller-owned scope, fencing recovery and revocation for writes.

        Callers that wait on provider or vault I/O must obtain a fresh control view
        and revalidate in their final write transaction. A cached principal alone
        never authorizes a later write.
        """
        session, _ = self._validate(control, verifier, lock=lock)
        return OwnerPrincipal(session.owner_uid, session.uid, session.authority_epoch)

    def authenticate(self, bearer: str) -> OwnerPrincipal:
        """Validate an existing bearer without updating any application state."""
        verifier = digest_owner_bearer(bearer)
        control = self.read_control()
        with self._transactions.transaction(read_only=True):
            return self.require_in_scope(control, verifier, lock=False)

    def keep_alive(self, bearer: str) -> None:
        """Apply a validated explicit idle extension without changing absolute expiry."""
        verifier = digest_owner_bearer(bearer)
        control = self.read_control()
        with self._transactions.transaction():
            session, now = self._validate(control, verifier, lock=True)
            self._sessions.touch(session.uid, now)

    def logout(self, bearer: str, operation_uid: UUID) -> None:
        """Revoke and audit together; propagate rather than hide uncertain commits."""
        verifier = digest_owner_bearer(bearer)
        control = self.read_control()
        with self._transactions.transaction():
            session, now = self._validate(control, verifier, lock=True)
            self._sessions.revoke(session.uid, now)
            self._audit.append(AuditEntry(
                uuid4(), AuditEventKind.LOGOUT, AuditActor.OWNER, session.owner_uid,
                AuditTarget.SESSION, session.uid, session.uid, operation_uid,
                AuditOutcome.SUCCEEDED, AuditReason.COMPLETED,
            ))

    def _validate(
        self, control: ReadyOwnerControl, verifier: bytes, *, lock: bool,
    ) -> tuple[OwnerSession, datetime]:
        """Measure database time after the installation and Session rows are read."""
        database = self._security.read(lock_for_admission=lock)
        require_ready_installation(control, database)
        session = self._sessions.by_verifier(verifier, lock=lock)
        now = self._sessions.now()
        if session is None or not session.is_current(
            now, owner_uid=control.owner_uid, authority_epoch=control.authority_epoch,
        ):
            raise OwnerAuthorizationError()
        return session, now
