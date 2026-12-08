"""Define the minimum PostgreSQL/Redis/verification capabilities consumed by Node."""

from datetime import datetime
from typing import Protocol
from uuid import UUID

from src.backend.domain.runtime_credential import RuntimePossession
from src.backend.domain.node_status import NodeAvailability
from src.backend.domain.runtime_observation import RuntimeObservation, RuntimeObservationSnapshot
from src.backend.domain.runtime_participation import NodeConfiguration, RuntimeAuthority, RuntimeChallenge, RuntimeSession


class NodeRepository(Protocol):
    """Read current authority and record Node evidence using an injected Session.

    NodeAvailabilityService/RuntimeParticipationService consume this port. The
    MVP-03B PostgreSQL adapter uses existing transaction semantics and raises
    PersistenceError on failures, never pretending failure is absence. No commit,
    Redis/crypto I/O, admin UPDATE for a locking read, or schema DDL occurs here.
    """

    def get_configuration(self, *, for_update: bool = False) -> NodeConfiguration | None:
        """Read the single local pair/mode after schema checks; None means uninitialized."""
        ...

    def save_mode(self, node_uid: UUID, mode: NodeAvailability) -> None:
        """Stage only desired mode on the caller-locked Node, with its shared audit.

        NodeAvailabilityService consumes this in a short write transaction.
        Preserve Node/Machine identity; missing identity is RegistryNotFoundError.
        No commit, Session reset, reconciliation or external I/O occurs here.
        Node owns this write; Backend delegates rather than writing it directly.
        """
        ...

    def get_authority(self, runtime_uid: UUID) -> RuntimeAuthority | None:
        """Read fresh Runtime/current public key; None means genuine Runtime absence."""
        ...

    def record_possession(self, evidence: RuntimePossession) -> bool:
        """Update only proof time if Runtime/key are still current and enabled.

        Enforce the current Runtime association, lifecycle, credential reference
        and nonrevoked key in the conditional database operation. False means
        changed authority; never overwrite key or administrative lifecycle facts.
        """
        ...

    def get_possession(self, runtime_uid: UUID, credential_uid: UUID) -> RuntimePossession | None:
        """Read recorded proof for this current authorized pair, or None without proof."""
        ...


class RuntimePresence(Protocol):
    """Provide Node-scoped transient Redis state, outside database transactions.

    RuntimeParticipationService consumes challenges/Sessions/observations; NodeAvailabilityService
    consumes health/reset. The MVP-03B Redis adapter raises NodeUnavailableError
    on operational failure, never converting it to an empty successful read.
    Use expiring keys and native atomic compare/update operations. No durable
    queue or second public authority is introduced by this presence contract.
    """

    def check_ready(self) -> None:
        """Verify Redis availability or raise NodeUnavailableError."""
        ...

    def reset(self) -> None:
        """Invalidate this Node's stale Sessions/challenges on startup/recovery only."""
        ...

    def put_challenge(self, challenge: RuntimeChallenge) -> None:
        """Store with expiry; no Session or authority is established."""
        ...

    def take_challenge(self, challenge_uid: UUID) -> RuntimeChallenge | None:
        """Atomically consume once, returning None when absent/expired/consumed."""
        ...

    def replace_session(self, session: RuntimeSession) -> None:
        """Atomically establish one current token per Runtime with 60-second expiry."""
        ...

    def get_session(self, token: str) -> RuntimeSession | None:
        """Resolve only a current unexpired token to its own Runtime, or None."""
        ...

    def renew_session(self, token: str, expires: datetime) -> RuntimeSession | None:
        """Compare current token atomically before renewing; never revive old tokens."""
        ...

    def mark_disconnecting(self, token: str) -> RuntimeSession | None:
        """Compare token and mark voluntary disconnect without extending expiry."""
        ...

    def remove_session(self, token: str) -> None:
        """Discard only the matching token; never remove a newer replacement."""
        ...

    def clear_runtime(self, runtime_uid: UUID) -> None:
        """Remove this Node/Runtime's Session and outstanding challenges only.

        RuntimeParticipationService calls under the shared authentication guard
        after checking the exact SUSPENDED transition. No other Runtime state or
        Node-wide reset is permitted. Return after confirmation; operational
        failure raises NodeUnavailableError. This is transient cleanup, not new
        durable authority or a generic revocation framework.
        """
        ...

    def put_observation(self, token: str, observation: RuntimeObservation) -> bool:
        """Atomically write only while token still owns this Runtime's current slot.

        RuntimeParticipationService calls outside SQL after current authority.
        Return false for an expired/replaced token. Retain latest value with an
        internal token digest, never expose/log that digest or token. A delayed
        old Session cannot overwrite newer evidence. ObservationUnavailableError
        is separate from Session/readiness failure; do not reset participation.
        Within the same current Session, replace only with a strictly newer
        Node timestamp at full native precision. Older/equal reports return true
        without replacing retained evidence. A new Session's first report replaces
        prior-Session evidence regardless of its old timestamp; no epoch is added.
        """
        ...

    def observation_snapshot(self, runtime_uid: UUID, credential_uid: UUID | None) -> RuntimeObservationSnapshot:
        """Atomically read latest evidence and its relation to the current slot.

        Owner observation queries supply the current eligible PostgreSQL key;
        None means ineligible. Report DISCONNECTED if no valid matching slot;
        retain prior evidence diagnostically with from_current_session false.
        A newly authenticated Session must report before old evidence is current.
        Missing observation is None; observation failure raises the separate
        ObservationUnavailableError. No token/digest leaves this adapter.
        """
        ...


class RuntimeSignatureVerifier(Protocol):
    """Verify Ed25519 via an established library outside SQL scopes.

    RuntimeParticipationService consumes this; MVP-03B implements it with
    cryptography public DER loading/type checking and signature verification.
    False means invalid proof. Operational/unsupported-key failures raise
    NodeUnavailableError without key, signature or protected diagnostics.
    """

    def verify(self, public_key: bytes, payload: bytes, signature: bytes) -> bool:
        """Verify exact challenge bytes; no custom algorithm or model reasoning."""
        ...
