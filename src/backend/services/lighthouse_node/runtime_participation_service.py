"""Coordinate programmatic Runtime proof, Sessions and heartbeat authority."""

from collections.abc import Callable
from contextlib import AbstractContextManager
from datetime import UTC, datetime, timedelta
from secrets import token_bytes, token_urlsafe
from threading import RLock
from uuid import UUID, uuid4

from src.backend.domain.errors import messages as error_messages
from src.backend.domain.errors.persistence import PersistenceError
from src.backend.domain.errors.registry import NodeUnavailableError, RegistryConflictError, RegistryNotFoundError
from src.backend.domain.errors.runtime_participation import ObservationUnavailableError, RuntimeAccessDeniedError
from src.backend.domain.administration import OwnerAuthority
from src.backend.domain.runtime_observation import OperationalState, RuntimeObservation
from src.backend.domain.node_status import NodeAvailability
from src.backend.domain.registry import RuntimeLifecycle
from src.backend.domain.runtime_credential import RuntimePossession
from src.backend.domain.runtime_participation import ConnectionState, RuntimeAuthority, RuntimeChallenge, RuntimeSession
from src.backend.services.contracts.runtime_participation import NodeRepository, RuntimePresence, RuntimeSignatureVerifier
from src.backend.services.contracts.transaction import TransactionManager
from src.backend.services.lighthouse_node.availability_service import NodeAvailabilityService
from src.backend.services.models.runtime_participation import (
    RuntimeAccessView, RuntimeAuthentication, RuntimeChallengeView, RuntimeSessionView,
    RuntimeObservationReport, RuntimeOperationalView,
)


def node_utc_now() -> datetime:
    """Supply current Node time without depending on Backend credential Services."""
    return datetime.now(UTC)


class RuntimeParticipationService:
    """Own Node participation; transport/MCP connections carry no independent authority.

    Database ports and transactions are worker-local. Redis/crypto capabilities
    are called outside those scopes. Integration code signs and heartbeats without
    a reasoning turn. This does not integrate or launch a particular Agent host.
    """

    def __init__(
        self, node_uid: UUID, repository: NodeRepository, transactions: TransactionManager,
        presence: RuntimePresence, verifier: RuntimeSignatureVerifier,
        availability: NodeAvailabilityService, *, clock: Callable[[], datetime] = node_utc_now,
        authentication_guard: AbstractContextManager | None = None,
    ) -> None:
        """Retain explicit identity, ports and same-process readiness coordination."""
        self._node_uid, self._repository, self._transactions = node_uid, repository, transactions
        self._presence, self._verifier, self._availability, self._clock = presence, verifier, availability, clock
        self._authentication_guard = authentication_guard if authentication_guard is not None else RLock()

    def _require_ready(self, *, admission: bool = False) -> None:
        """Require current dependencies; only new authentication requires ENABLED."""
        status = self._availability.get_status()
        if not status.ready or status.node is None or status.node.uid != self._node_uid:
            raise NodeUnavailableError(error_messages.NODE_IS_NOT_READY_FOR_RUNTIME_OPERATIONS)
        if admission and status.desired_mode is not NodeAvailability.ENABLED:
            raise RuntimeAccessDeniedError(error_messages.NEW_RUNTIME_AUTHENTICATION_IS_SUSPENDED)

    def _current(self, runtime_uid: UUID, credential_uid: UUID | None = None, *, admission: bool = False) -> RuntimeAuthority:
        """Evaluate freshly read authority within the caller's existing SQL scope."""
        configuration = self._repository.get_configuration()
        authority = self._repository.get_authority(runtime_uid)
        if configuration is None or configuration.node.uid != self._node_uid:
            raise NodeUnavailableError(error_messages.RUNTIME_AUTHORITY_LOCAL_NODE_IDENTITY_UNAVAILABLE)
        if admission and configuration.desired_mode is not NodeAvailability.ENABLED:
            raise RuntimeAccessDeniedError(error_messages.NEW_RUNTIME_AUTHENTICATION_IS_SUSPENDED)
        if authority is None or not authority.permits(self._node_uid, credential_uid):
            raise RuntimeAccessDeniedError(error_messages.RUNTIME_CREDENTIAL_OR_PARTICIPATION_IS_NOT_CURRENT)
        return authority

    def _authority(self, runtime_uid: UUID, credential_uid: UUID | None = None, *, admission: bool = False) -> RuntimeAuthority:
        """Read current eligibility without holding resources across external I/O."""
        try:
            with self._transactions.transaction(read_only=True):
                return self._current(runtime_uid, credential_uid, admission=admission)
        except PersistenceError:
            self._availability.invalidate()
            raise NodeUnavailableError(error_messages.POSTGRESQL_AUTHORITY_IS_UNAVAILABLE) from None

    def begin_authentication(self, runtime_uid: UUID) -> RuntimeChallengeView:
        """Serialize challenge creation with targeted suspended-Runtime cleanup."""
        with self._authentication_guard:
            return self._begin_authentication(runtime_uid)

    def _begin_authentication(self, runtime_uid: UUID) -> RuntimeChallengeView:
        """Issue one 60-second challenge for the current credential, without a Session.

        Integrations sign the exact returned bytes using their local private key.
        The fixed context prefix, identities and randomness bind this challenge;
        no custom cryptography or reusable proof inventory is introduced.
        """
        self._require_ready(admission=True)
        authority = self._authority(runtime_uid, admission=True)
        credential_uid = authority.credential.uid
        challenge_uid = uuid4()
        payload = b"lighthouse.runtime-auth.v1\0" + runtime_uid.bytes + credential_uid.bytes + challenge_uid.bytes + token_bytes(32)
        challenge = RuntimeChallenge(challenge_uid, runtime_uid, credential_uid, payload, self._clock() + timedelta(seconds=60))
        self._presence.put_challenge(challenge)
        self._authority(runtime_uid, credential_uid, admission=True)
        return RuntimeChallengeView.model_validate(challenge)

    def authenticate(self, request: RuntimeAuthentication) -> RuntimeSessionView:
        """Serialize proof admission/publication with targeted authority cleanup."""
        with self._authentication_guard:
            return self._authenticate(request)

    def _authenticate(self, request: RuntimeAuthentication) -> RuntimeSessionView:
        """Consume proof once, persist current possession and establish one Session.

        Invalid/expired challenges and current-authority failures deny access.
        Crypto and Redis calls are outside SQL. A final authority read follows
        Redis admission; failure never returns a usable positive authentication.
        """
        self._require_ready(admission=True)
        self._authority(request.runtime_uid, admission=True)
        challenge = self._presence.take_challenge(request.challenge_uid)
        if challenge is None or challenge.runtime_uid != request.runtime_uid or challenge.expires_datetime <= self._clock():
            raise RuntimeAccessDeniedError(error_messages.AUTHENTICATION_CHALLENGE_IS_UNAVAILABLE)
        authority = self._authority(request.runtime_uid, challenge.credential_uid, admission=True)
        if not self._verifier.verify(authority.credential.public_key, challenge.payload, request.signature):
            raise RuntimeAccessDeniedError(error_messages.RUNTIME_PROOF_COULD_NOT_BE_VERIFIED)
        now = self._clock()
        if challenge.expires_datetime <= now:
            raise RuntimeAccessDeniedError(error_messages.AUTHENTICATION_CHALLENGE_EXPIRED)
        try:
            with self._transactions.transaction():
                self._current(request.runtime_uid, challenge.credential_uid, admission=True)
                if not self._repository.record_possession(RuntimePossession(request.runtime_uid, challenge.credential_uid, now)):
                    raise RuntimeAccessDeniedError(error_messages.CREDENTIAL_CHANGED_DURING_AUTHENTICATION)
        except PersistenceError:
            self._availability.invalidate()
            raise NodeUnavailableError(error_messages.RUNTIME_POSSESSION_COMMIT_COULD_NOT_BE_CONFIRMED) from None
        session = RuntimeSession(request.runtime_uid, challenge.credential_uid, token_urlsafe(32), now + timedelta(seconds=60))
        self._presence.replace_session(session)
        try:
            self._authority(request.runtime_uid, challenge.credential_uid, admission=True)
        except (RuntimeAccessDeniedError, NodeUnavailableError):
            try:
                self._presence.remove_session(session.token)
            except NodeUnavailableError:
                pass  # Unreturned token remains unauthorized by current PostgreSQL checks.
            raise
        return RuntimeSessionView(runtime_uid=session.runtime_uid, credential_uid=session.credential_uid,
                                  token=session.token, expires_datetime=session.expires_datetime)

    def report_observation(self, report: RuntimeObservationReport, *, token: str) -> RuntimeObservation:
        """Record good-faith state only while this exact Session still owns its slot.

        Identity/time come from Node; source is declared by the authenticated
        integration, not independent proof of host internals. Redis compares the
        current token atomically at the write, after SQL has ended. A replaced
        token is denied; observation failure does not invalidate Session readiness.
        An older/equal report on the same Session is acknowledged without replacing
        newer evidence. The returned value acknowledges this submitted report;
        observations() supplies the latest effective Owner projection.
        """
        access = self.get_access(token)
        observation = RuntimeObservation(access.runtime_uid, report.state, self._clock(), report.source)
        if not self._presence.put_observation(token, observation):
            raise RuntimeAccessDeniedError(error_messages.RUNTIME_SESSION_CHANGED_BEFORE_OBSERVATION_STORAGE)
        return observation

    def observations(self, runtime_uids: tuple[UUID, ...], *, owner: OwnerAuthority) -> tuple[RuntimeOperationalView, ...]:
        """Read bounded Owner snapshots without making stale evidence current.

        PostgreSQL establishes local identities/current eligibility before Redis.
        Missing identities raise RegistryNotFoundError. Each Redis snapshot relates
        the latest value to the current slot/key; no Session digest is exposed.
        Failed observation reads yield UNKNOWN and unverifiable connection, not a
        false disconnected observation or an otherwise unnecessary Session reset.
        """
        if len(runtime_uids) > 100:
            raise ValueError(error_messages.AT_MOST_100_RUNTIME_OBSERVATION_SNAPSHOTS_MAY_BE_REQUESTED)
        with self._transactions.transaction(read_only=True):
            configuration = self._repository.get_configuration()
            if configuration is None or configuration.node.uid != self._node_uid:
                raise NodeUnavailableError(error_messages.LOCAL_NODE_IDENTITY_UNAVAILABLE)
            eligible = []
            for uid in runtime_uids:
                authority = self._repository.get_authority(uid)
                if authority is None or authority.runtime.node_uid != self._node_uid:
                    raise RegistryNotFoundError(error_messages.RUNTIME_DOES_NOT_BELONG_TO_THE_LOCAL_NODE)
                eligible.append((uid, authority.credential.uid if authority.permits(self._node_uid) else None))
        result = []
        for uid, credential_uid in eligible:
            try:
                snapshot = self._presence.observation_snapshot(uid, credential_uid)
            except ObservationUnavailableError:
                result.append(RuntimeOperationalView(runtime_uid=uid,
                    connection_state=ConnectionState.DISCONNECTED if credential_uid is None else None,
                    operational_state=OperationalState.UNKNOWN, observation=None, stale=False))
                continue
            current = (credential_uid is not None and snapshot.from_current_session
                       and snapshot.connection_state is not ConnectionState.DISCONNECTED
                       and snapshot.observation is not None and snapshot.observation.fresh_at(self._clock()))
            result.append(RuntimeOperationalView(runtime_uid=uid,
                connection_state=snapshot.connection_state if credential_uid is not None else ConnectionState.DISCONNECTED,
                operational_state=snapshot.state_at(self._clock()) if current else OperationalState.UNKNOWN,
                observation=snapshot.observation, stale=snapshot.observation is not None and not current))
        return tuple(result)

    def clear_runtime_authority(self, runtime_uid: UUID, suspended_datetime: datetime) -> None:
        """Confirm one exact suspended transition has no old transient authority.

        Protected Backend transport supplies the request. The shared process guard
        drains prior Begin/Authenticate operations and prevents new publication
        during cleanup. SQL ends before Redis. A delayed request against a newer
        lifecycle transition is refused; no Session token is returned or logged.
        """
        with self._authentication_guard:
            self._require_ready()
            with self._transactions.transaction(read_only=True):
                authority = self._repository.get_authority(runtime_uid)
                if (authority is None or authority.runtime.node_uid != self._node_uid
                        or authority.runtime.lifecycle is not RuntimeLifecycle.SUSPENDED
                        or authority.runtime.lifecycle_changed_datetime != suspended_datetime):
                    raise RegistryConflictError(error_messages.RUNTIME_SUSPENDED_TRANSITION_CHANGED)
            self._presence.clear_runtime(runtime_uid)

    def get_access(self, token: str) -> RuntimeAccessView:
        """Resolve this opaque Session and recheck current PostgreSQL participation.

        The readiness check reads PostgreSQL before Redis lookup. The final read
        checks the resolved Runtime/current key. Suspension/revocation therefore
        denies stale Redis tokens without relying on Backend availability.
        Recheck the exact current Redis token after SQL so cleanup/reactivation
        between those reads cannot reuse the previously resolved Session.
        """
        self._require_ready()
        session = self._presence.get_session(token)
        if session is None or not session.valid_at(self._clock()):
            raise RuntimeAccessDeniedError(error_messages.RUNTIME_SESSION_IS_EXPIRED_OR_UNAVAILABLE)
        self._authority(session.runtime_uid, session.credential_uid)
        current = self._presence.get_session(token)
        if current is None or not current.valid_at(self._clock()):
            raise RuntimeAccessDeniedError(error_messages.RUNTIME_SESSION_CHANGED_DURING_ACCESS_ADMISSION)
        return RuntimeAccessView.model_validate(current)

    def heartbeat(self, token: str) -> RuntimeAccessView:
        """Renew the current token for 60 seconds; clients send every 15 seconds."""
        access = self.get_access(token)
        session = self._presence.renew_session(token, self._clock() + timedelta(seconds=60))
        if session is None or not session.valid_at(self._clock()):
            raise RuntimeAccessDeniedError(error_messages.RUNTIME_SESSION_CANNOT_BE_RENEWED)
        self._authority(access.runtime_uid, access.credential_uid)
        return RuntimeAccessView.model_validate(session)

    def disconnect(self, token: str) -> RuntimeAccessView:
        """Mark voluntary DISCONNECTING without a new expiry or shutdown protocol."""
        access = self.get_access(token)
        session = self._presence.mark_disconnecting(token)
        if session is None:
            raise RuntimeAccessDeniedError(error_messages.RUNTIME_SESSION_IS_NO_LONGER_CURRENT)
        self._authority(access.runtime_uid, access.credential_uid)
        return RuntimeAccessView.model_validate(session)
