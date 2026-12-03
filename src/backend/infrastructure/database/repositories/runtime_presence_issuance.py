"""Keep A1 nonce cache and bounded durable accounting in the Registry transaction."""

from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import delete, func, insert, select, update
from sqlalchemy.orm import Session

from src.backend.domain.errors.persistence import PersistenceError
from src.backend.domain.runtime_presence_admission import PresenceIssuanceWindow
from src.backend.domain.runtime_presence_issuance import (
    EphemeralPresenceProof, PresenceIssuanceDetail, PresenceIssuanceSlots, PresenceIssuanceStatus,
)
from src.backend.infrastructure.database.models.runtime_authority_records import (
    RuntimeAuthenticationChallengeRecord as LegacyProof, RuntimeSessionRecord as SessionRecord,
)
from src.backend.infrastructure.database.models.runtime_presence_records import (
    RuntimePresenceAdmissionRecord as Admission, RuntimePresenceChallengeRecord as Proof,
    RuntimeSessionPresenceRecord as Presence,
)
from src.backend.infrastructure.database.repositories._operations import operation


def _stored(value: PresenceIssuanceDetail | None) -> dict | None:
    """Serialize the finite exact descriptor without storing the cache plaintext."""
    if value is None:
        return None
    return {
        "intent_number": value.intent_number, "recovery_number": value.recovery_number,
        "fingerprint": value.fingerprint, "parent_fingerprint": value.parent_fingerprint,
        "proof_uid": str(value.proof_uid) if value.proof_uid else None,
        "issued_at": value.issued_at.isoformat() if value.issued_at else None,
        "expires_at": value.expires_at.isoformat() if value.expires_at else None,
        "status": None if value.status is None else value.status.value,
    }


def _native(value: dict | None) -> PresenceIssuanceDetail | None:
    """Translate exact persisted public metadata without permissive coercion."""
    if value is None:
        return None
    try:
        proof_uid = UUID(value["proof_uid"]) if value["proof_uid"] else None
        result = PresenceIssuanceDetail(
            value["intent_number"], value["recovery_number"], value["fingerprint"], value["parent_fingerprint"],
            proof_uid, datetime.fromisoformat(value["issued_at"]) if value["issued_at"] else None,
            datetime.fromisoformat(value["expires_at"]) if value["expires_at"] else None,
            None if value["status"] is None else PresenceIssuanceStatus(value["status"]),
        )
        if (_stored(result) != value or type(result.intent_number) is not int
                or result.intent_number < 1 or (result.recovery_number is not None and
                    (type(result.recovery_number) is not int or result.recovery_number < 1))
                or (result.issued_at is None or result.expires_at is None) != (proof_uid is None)
                or (result.issued_at is not None and (result.issued_at.utcoffset() is None or
                    result.expires_at is None or result.expires_at.utcoffset() is None or
                    not result.issued_at < result.expires_at))):
            raise ValueError
        return result
    except (ValueError, TypeError, KeyError, AttributeError):
        raise PersistenceError() from None


class SqlRuntimePresenceIssuanceStore:
    """Use the exact worker transaction; never store a pulse or nonce in audit."""

    def __init__(self, db: Session) -> None:
        """Bind the shared SQLAlchemy Session without opening any scope."""
        self._db = db

    def slots(self, presence_uid: UUID, *, lock: bool) -> PresenceIssuanceSlots | None:
        """Read three fixed-size public descriptor slots as immutable native values."""
        query = select(Presence.pending_intent, Presence.closed_intent, Presence.recovery_intent).where(
            Presence.uid == presence_uid,
        )
        if lock:
            query = query.with_for_update(of=Presence)
        with operation(self._db):
            result = self._db.execute(query).one_or_none()
            return None if result is None else PresenceIssuanceSlots(*(_native(value) for value in result))

    def save_slots(self, presence_uid: UUID, value: PresenceIssuanceSlots) -> bool:
        """Update only the descriptors of the exact already locked Session."""
        with operation(self._db):
            return self._db.scalar(update(Presence).where(Presence.uid == presence_uid).values(
                pending_intent=_stored(value.pending), closed_intent=_stored(value.closed),
                recovery_intent=_stored(value.recovery),
            ).returning(Presence.uid)) is not None

    def proof(self, uid: UUID) -> EphemeralPresenceProof | None:
        """Read one exact proof with no access through Owner metadata."""
        query = select(Proof).where(Proof.uid == uid)
        query = query.execution_options(populate_existing=True)
        with operation(self._db):
            row = self._db.scalar(query)
            if row is None:
                return None
            return EphemeralPresenceProof(row.uid, row.presence_uid, row.intent_number, row.recovery_number,
                                          row.fingerprint, row.issued_at, row.expires_at, row.nonce_hash,
                                          row.public_nonce)

    def add_proof(self, proof: EphemeralPresenceProof) -> None:
        """Allocate one independent proof; SQL uniqueness disallows double issuance."""
        with operation(self._db):
            self._db.execute(insert(Proof).values(
                uid=proof.uid, presence_uid=proof.presence_uid, intent_number=proof.intent_number,
                recovery_number=proof.recovery_number, fingerprint=proof.fingerprint,
                issued_at=proof.issued_at, expires_at=proof.expires_at,
                nonce_hash=proof.nonce_hash, public_nonce=proof.nonce,
            ))

    def delete_proof(self, uid: UUID, presence_uid: UUID) -> bool:
        """Irreversibly redact the exact transient proof by removing only its cache row."""
        with operation(self._db):
            return self._db.scalar(delete(Proof).where(
                Proof.uid == uid, Proof.presence_uid == presence_uid,
            ).returning(Proof.uid)) is not None

    def prune_expired(self, now: datetime) -> None:
        """Erase a bounded batch; immutable public descriptor history stays intact."""
        expired = select(Proof.uid).where(Proof.expires_at <= now).order_by(Proof.expires_at, Proof.uid).limit(400)
        with operation(self._db):
            self._db.execute(delete(Proof).where(Proof.uid.in_(expired)))

    def lock_charge_windows(self, certificate_uid: UUID) -> None:
        """Lock the global and certificate windows in a consistent order."""
        with operation(self._db):
            for clause in (Admission.machine_certificate_uid.is_(None),
                           Admission.machine_certificate_uid == certificate_uid):
                self._db.execute(select(Admission.uid).where(clause).with_for_update(of=Admission)).all()

    def issue_charge(self, certificate_uid: UUID, now: datetime) -> None:
        """Charge global then certificate scopes with the same fresh locking instant."""
        with operation(self._db):
            self._charge(None, now)
            self._charge(certificate_uid, now)

    def _charge(self, certificate_uid: UUID | None, now: datetime) -> None:
        """Validate one existing bounded clock sequence or allocate its first charge."""
        clause = Admission.machine_certificate_uid.is_(None) if certificate_uid is None else (
            Admission.machine_certificate_uid == certificate_uid
        )
        row = self._db.execute(select(Admission.uid, Admission.accepted).where(clause)
                               .with_for_update(of=Admission)).one_or_none()
        window = PresenceIssuanceWindow(() if row is None else tuple(row.accepted)).charge(now)
        if row is None:
            self._db.execute(insert(Admission).values(
                uid=uuid4(), machine_certificate_uid=certificate_uid, accepted=list(window.accepted),
            ))
        else:
            self._db.execute(update(Admission).where(Admission.uid == row.uid).values(accepted=list(window.accepted)))

    def open_counts(self, runtime_uid: UUID, certificate_uid: UUID, now: datetime) -> tuple[int, int, int]:
        """Count one class globally and both classes for only the real Runtime/cert pair."""
        with operation(self._db):
            count = self._db.scalar(select(func.count()).select_from(Proof).where(Proof.expires_at > now))
            presence_pair = self._db.scalar(select(func.count()).select_from(Proof).join(
                Presence, Presence.uid == Proof.presence_uid,
            ).join(SessionRecord, SessionRecord.uid == Presence.session_uid).where(
                Proof.expires_at > now, Presence.runtime_uid == runtime_uid,
                SessionRecord.machine_certificate_uid == certificate_uid,
            ))
            legacy_pair = self._db.scalar(select(func.count()).select_from(LegacyProof).where(
                LegacyProof.expires_at > now, LegacyProof.runtime_uid == runtime_uid,
                LegacyProof.machine_certificate_uid == certificate_uid, LegacyProof.consumed_at.is_(None),
                LegacyProof.invalidated_at.is_(None),
            ))
            return int(count), int(presence_pair), int(legacy_pair)
