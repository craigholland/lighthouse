"""Database mechanics for active credentials and one-use login challenges."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import func, insert, select, update
from sqlalchemy.orm import Session

from src.backend.domain.errors.owner_security import OwnerAuthorizationError
from src.backend.domain.owner_ceremony import OwnerAuthenticator, OwnerLoginChallenge
from src.backend.infrastructure.database.models.owner_ceremony_record import (
    OwnerAuthenticatorRecord, OwnerLoginChallengeRecord,
)
from src.backend.infrastructure.database.repositories._operations import operation


class OwnerCeremonyRepository:
    """Participate in the request's existing transaction; never begin or commit one."""

    def __init__(self, session: Session) -> None:
        """Bind the adapter to the worker-local Session."""
        self._session = session

    def active_credentials(self, owner_uid: UUID) -> tuple[bytes, ...]:
        """Allow at most 16 active keys and fail closed rather than truncate."""
        table = OwnerAuthenticatorRecord
        with operation(self._session):
            ids = tuple(self._session.scalars(
                select(table.credential_id).where(
                    table.owner_uid == owner_uid, table.revoked_at.is_(None),
                ).order_by(table.uid).limit(17)
            ))
            if len(ids) > 16:
                raise OwnerAuthorizationError()
            return ids

    def credential(self, owner_uid: UUID, credential_id: bytes) -> OwnerAuthenticator | None:
        """Read the exact active key for this Owner."""
        t = OwnerAuthenticatorRecord
        with operation(self._session):
            row = self._session.execute(
                select(t.uid, t.owner_uid, t.credential_id, t.public_key, t.sign_count)
                .where(t.owner_uid == owner_uid, t.credential_id == credential_id,
                       t.revoked_at.is_(None))
            ).one_or_none()
            return None if row is None else OwnerAuthenticator(*row)

    def count_issued(self, owner_uid: UUID, since: datetime) -> int:
        """Count recent issuance, including already consumed challenges."""
        t = OwnerLoginChallengeRecord
        with operation(self._session):
            return self._session.execute(select(func.count()).select_from(t).where(
                t.owner_uid == owner_uid, t.issued_at > since,
            )).scalar_one()

    def issue(self, challenge: OwnerLoginChallenge) -> None:
        """Insert an unconsumed challenge in the current write transaction."""
        with operation(self._session):
            self._session.execute(insert(OwnerLoginChallengeRecord).values(
                uid=challenge.uid, owner_uid=challenge.owner_uid,
                authority_epoch=challenge.authority_epoch, challenge=challenge.challenge,
                issued_at=challenge.issued_at, expires_at=challenge.expires_at,
            ))

    def challenge(self, uid: UUID) -> OwnerLoginChallenge | None:
        """Return current stored proof state without exposing ORM records."""
        t = OwnerLoginChallengeRecord
        with operation(self._session):
            row = self._session.execute(select(
                t.uid, t.owner_uid, t.authority_epoch, t.challenge, t.issued_at,
                t.expires_at, t.consumed_at, t.attempted_at,
            ).where(t.uid == uid)).one_or_none()
            return None if row is None else OwnerLoginChallenge(*row)

    def reserve_attempt(self, uid: UUID, now: datetime) -> None:
        """Allow one attempt per challenge even when verification subsequently fails."""
        t = OwnerLoginChallengeRecord
        with operation(self._session):
            changed = self._session.execute(update(t).where(
                t.uid == uid, t.attempted_at.is_(None), t.consumed_at.is_(None),
                t.issued_at <= now, t.expires_at > now,
            ).values(attempted_at=now).returning(t.uid)).scalar_one_or_none()
            if changed is None:
                raise OwnerAuthorizationError()

    def consume(self, uid: UUID, now: datetime) -> None:
        """Fence replay and expiration in the same write as Session issuance."""
        t = OwnerLoginChallengeRecord
        with operation(self._session):
            changed = self._session.execute(update(t).where(
                t.uid == uid, t.attempted_at.is_not(None), t.consumed_at.is_(None),
                t.issued_at <= now, t.expires_at > now,
            ).values(consumed_at=now).returning(t.uid)).scalar_one_or_none()
            if changed is None:
                raise OwnerAuthorizationError()

    def advance_counter(self, credential: OwnerAuthenticator, new_count: int) -> None:
        """Fence replacement, revocation, and counter races."""
        t = OwnerAuthenticatorRecord
        with operation(self._session):
            changed = self._session.execute(update(t).where(
                t.uid == credential.uid, t.owner_uid == credential.owner_uid,
                t.public_key == credential.public_key, t.sign_count == credential.sign_count,
                t.revoked_at.is_(None),
            ).values(sign_count=new_count).returning(t.uid)).scalar_one_or_none()
            if changed is None:
                raise OwnerAuthorizationError()

    def install_verified(self, credential: OwnerAuthenticator, now: datetime) -> None:
        """Preserve history while retiring old Owner key and login authority in scope."""
        keys, challenges = OwnerAuthenticatorRecord, OwnerLoginChallengeRecord
        with operation(self._session):
            self._session.execute(update(keys).where(
                keys.owner_uid == credential.owner_uid, keys.revoked_at.is_(None),
            ).values(revoked_at=now))
            self._session.execute(update(challenges).where(
                challenges.owner_uid == credential.owner_uid, challenges.consumed_at.is_(None),
            ).values(consumed_at=now))
            self._session.execute(insert(keys).values(
                uid=credential.uid, owner_uid=credential.owner_uid,
                credential_id=credential.credential_id, public_key=credential.public_key,
                sign_count=credential.sign_count,
            ))
