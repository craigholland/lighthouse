"""Server-side Owner login with fixed-profile WebAuthn and atomic Session issue."""

from dataclasses import dataclass, field, replace
from datetime import timedelta
from secrets import token_bytes, token_urlsafe
from uuid import UUID, uuid4

from src.backend.domain.errors.owner_security import OwnerAuthorizationError
from src.backend.domain.owner_audit import (
    AuditActor, AuditEntry, AuditEventKind, AuditOutcome, AuditReason, AuditTarget,
)
from src.backend.domain.owner_ceremony import OwnerLoginChallenge
from src.backend.domain.owner_session import OwnerSession
from src.backend.services.contracts.owner_audit_repository import OwnerAuditStore
from src.backend.services.contracts.owner_ceremony_repository import OwnerCeremonyStore
from src.backend.services.contracts.owner_control import OwnerControlReader
from src.backend.services.contracts.owner_security_repository import OwnerSecurityStore
from src.backend.services.contracts.owner_session_repository import OwnerSessionStore
from src.backend.services.contracts.owner_webauthn import OwnerWebAuthnVerifier, VerifiedOwnerCredential
from src.backend.services.contracts.transaction import TransactionManager
from src.backend.services.owner_admission import require_ready_installation
from src.backend.services.owner_session_authority import digest_owner_bearer

_WINDOW = timedelta(minutes=2)
_MAX_ISSUED = 8


@dataclass(frozen=True, slots=True)
class LoginOptions:
    """One public challenge identity and native authenticator options."""

    challenge_uid: UUID
    options_json: str = field(repr=False)


@dataclass(frozen=True, slots=True)
class LoginResult:
    """SSOT session identity and bearer delivered only to the native HTTPS client."""

    session_uid: UUID
    bearer: str = field(repr=False)


class OwnerLogin:
    """Serialize attempts and publish a bearer only after the issuance transaction."""

    def __init__(
        self, control: OwnerControlReader, security: OwnerSecurityStore, sessions: OwnerSessionStore,
        ceremonies: OwnerCeremonyStore, verifier: OwnerWebAuthnVerifier,
        audit: OwnerAuditStore, transactions: TransactionManager,
    ) -> None:
        """Inject the protected record, crypto verifier and worker-local repositories."""
        self._control = control
        self._security = security
        self._sessions = sessions
        self._ceremonies = ceremonies
        self._verifier = verifier
        self._audit = audit
        self._transactions = transactions

    def begin(self) -> LoginOptions:
        """Issue a two-minute challenge for existing Owner keys only."""
        control = self._control.read_ready()
        with self._transactions.transaction():
            require_ready_installation(control, self._security.read_for_transition())
            now = self._sessions.now()
            ids = self._ceremonies.active_credentials(control.owner_uid)
            if not ids or self._ceremonies.count_issued(control.owner_uid, now - _WINDOW) >= _MAX_ISSUED:
                raise OwnerAuthorizationError()
            proof = OwnerLoginChallenge(
                uuid4(), control.owner_uid, control.authority_epoch, token_bytes(32), now, now + _WINDOW,
            )
            options = self._verifier.assertion_options(ids, proof.challenge)
            self._ceremonies.issue(proof)
        return LoginOptions(proof.uid, options)

    def finish(self, challenge_uid: UUID, credential_id: bytes, response: bytes) -> LoginResult:
        """Reserve exactly one verification attempt and commit issuance after revalidation."""
        control = self._control.read_ready()
        with self._transactions.transaction():
            require_ready_installation(control, self._security.read_for_transition())
            now = self._sessions.now()
            proof = self._ceremonies.challenge(challenge_uid)
            if proof is None or not proof.is_current(now, control.owner_uid, control.authority_epoch):
                raise OwnerAuthorizationError()
            if not 0 < len(credential_id) <= 1024:
                raise OwnerAuthorizationError()
            credential = self._ceremonies.credential(control.owner_uid, credential_id)
            if credential is None:
                raise OwnerAuthorizationError()
            self._ceremonies.reserve_attempt(challenge_uid, now)
            reserved = replace(proof, attempted_at=now)
        try:
            count = self._verifier.verify_assertion(
                response, reserved.challenge,
                VerifiedOwnerCredential(credential.credential_id, credential.public_key,
                                        credential.sign_count),
                control.owner_uid,
            )
        except OwnerAuthorizationError:
            with self._transactions.transaction():
                self._audit.append(AuditEntry(
                    uuid4(), AuditEventKind.LOGIN, AuditActor.UNVERIFIED, None,
                    AuditTarget.CEREMONY, challenge_uid, None, challenge_uid,
                    AuditOutcome.DENIED, AuditReason.INVALID_PROOF,
                ))
            raise
        current = self._control.read_ready()
        bearer = token_urlsafe(32)
        with self._transactions.transaction():
            require_ready_installation(current, self._security.read_for_transition())
            now = self._sessions.now()
            if (
                current != control
                or not reserved.is_current(now, current.owner_uid, current.authority_epoch)
                or self._ceremonies.challenge(challenge_uid) != reserved
            ):
                raise OwnerAuthorizationError()
            session = OwnerSession(uuid4(), current.owner_uid, current.authority_epoch, now, now)
            self._ceremonies.advance_counter(credential, count)
            self._ceremonies.consume(challenge_uid, now)
            self._sessions.replace(session, digest_owner_bearer(bearer))
            for kind, target, uid in (
                (AuditEventKind.CHALLENGE_CONSUMED, AuditTarget.CEREMONY, challenge_uid),
                (AuditEventKind.LOGIN, AuditTarget.SESSION, session.uid),
            ):
                self._audit.append(AuditEntry(
                    uuid4(), kind, AuditActor.OWNER, current.owner_uid, target, uid,
                    session.uid, challenge_uid, AuditOutcome.SUCCEEDED, AuditReason.COMPLETED,
                ))
        return LoginResult(session.uid, bearer)
