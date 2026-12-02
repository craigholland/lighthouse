"""Define transaction-local capabilities for exact enrollment and Machine trust."""

from datetime import datetime
from typing import Protocol
from uuid import UUID

from src.backend.domain.machine_certificate import MachineCertificate
from src.backend.domain.runtime_enrollment import EnrollmentAuthorization, EnrollmentCandidate, EnrollmentTarget
from src.backend.domain.runtime_key_transition import RuntimeKeyTransition, TransitionState


class RuntimeEnrollmentStore(Protocol):
    """Use native values under the inherited installation and Registry fences.

    Expect sanitized PersistenceError for storage failure. Conditional false
    results are state conflicts; do not retry requests or commit independently.
    """

    def machine_active(self, uid: UUID) -> bool:
        """Lock one registered Machine and report whether its lifecycle is active."""
        ...

    def certificate(self, uid: UUID, *, lock: bool) -> MachineCertificate | None:
        """Resolve exactly one leaf registration, not a different leaf for its Machine."""
        ...

    def certificate_for_fingerprint(self, fingerprint: str) -> MachineCertificate | None:
        """Lock the exact registered proxy-derived public fingerprint, if present."""
        ...

    def add_certificate(self, cert: MachineCertificate) -> None:
        """Record verified public leaf metadata without admitting it to Caddy."""
        ...

    def observe_certificate(self, uid: UUID, now: datetime) -> bool:
        """Update observation only while the leaf remains registered and not revoked."""
        ...

    def activate_certificate(self, uid: UUID, now: datetime) -> bool:
        """Activate exactly the still-registered leaf; never revive a prior leaf."""
        ...

    def certificate_generation_cutoff(self, epoch: int) -> datetime | None:
        """Find the earliest valid issuance time after exceptional Owner recovery."""
        ...

    def confirm_network_revocation(self, uid: UUID, observed_at: datetime) -> bool:
        """Append one external observation for an already application-revoked exact leaf."""
        ...

    def fingerprint_retired(self, kind: str, fingerprint: str) -> bool:
        """Consult permanent retired trust evidence, including missing backup rows."""
        ...

    def target_available(self, target: EnrollmentTarget, *, pending: bool, lock: bool) -> bool:
        """Confirm the exact open association, active parent and Machine, and Runtime lifecycle."""
        ...

    def authorization(self, uid: UUID, *, lock: bool) -> EnrollmentAuthorization | None:
        """Resolve only the exact initial or transition authorization."""
        ...

    def add_authorization(self, item: EnrollmentAuthorization) -> None:
        """Persist one fresh verifier and exact Owner operation binding."""
        ...

    def retire_expired(self, runtime_uid: UUID, now: datetime) -> None:
        """Close expired enrollment attempts and their still-unproven candidate keys."""
        ...

    def has_unfinished(self, runtime_uid: UUID) -> bool:
        """Report any unresolved initial operation or unused, unrevoked authorization."""
        ...

    def consume_authorization(self, uid: UUID, now: datetime) -> bool:
        """Consume one exact unrevoked, unexpired authorization or return false."""
        ...

    def revoke_authorization(self, uid: UUID, now: datetime) -> bool:
        """Revoke an exact unfinished initial grant and its pending candidate, if any."""
        ...

    def candidate(self, operation_uid: UUID, *, lock: bool) -> EnrollmentCandidate | None:
        """Read an enrollment candidate or its original durable outcome."""
        ...

    def add_candidate(self, value: EnrollmentCandidate) -> None:
        """Append public key and exact enrollment operation together without activation."""
        ...

    def activate_candidate(self, candidate: EnrollmentCandidate, now: datetime) -> bool:
        """Claim the pending key, Runtime and original receipt in the caller's transaction."""
        ...

    def transition(self, uid: UUID, *, lock: bool) -> RuntimeKeyTransition | None:
        """Resolve only the referenced transition and its historical receipt."""
        ...

    def source_matches(self, value: RuntimeKeyTransition, *, lock: bool) -> bool:
        """Compare exact source slots and destination lifecycle under Registry serialization."""
        ...

    def add_transition(self, value: RuntimeKeyTransition) -> None:
        """Store immutable source and destination intent without granting authority."""
        ...

    def open_transition(self, runtime_uid: UUID) -> UUID | None:
        """Lock the single unresolved transition, if it exists."""
        ...

    def set_transition_candidate(self, uid: UUID, key_uid: UUID, now: datetime) -> bool:
        """Associate the first exact uploaded key while preparation is unexpired."""
        ...

    def prove_transition(self, uid: UUID, key_uid: UUID, now: datetime) -> bool:
        """Persist proof for the exact candidate without activating it."""
        ...

    def end_transition(self, uid: UUID, state: TransitionState, now: datetime) -> bool:
        """Atomically cancel or expire unfinished work and retire the candidate."""
        ...

    def transfer_authority(self, item: RuntimeKeyTransition, now: datetime) -> None:
        """Fence the old Runtime authority while preserving this proven candidate."""
        ...

    def finish_transition(self, item: RuntimeKeyTransition, result: UUID, now: datetime) -> bool:
        """Activate the proven key and finish the original durable transition receipt."""
        ...
