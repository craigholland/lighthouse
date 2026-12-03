"""Run one exact journal-bound heartbeat and signed reconciliation without hidden retries."""

from dataclasses import replace
from datetime import timedelta
from hashlib import sha256
import json
from math import ceil
from time import monotonic

from pydantic import ValidationError

from src.backend.domain.errors.runtime_client import (
    RuntimeClientProtocolError, RuntimeJournalHeldError, RuntimePresenceRateLimitedError,
)
from src.backend.domain.runtime_client_attempt import HeartbeatAttemptPhase, PresenceAttempt, RuntimeAttemptPhase, RuntimeJournalState
from src.backend.domain.runtime_enrollment import EnrollmentTarget
from src.backend.domain.runtime_presence import PresenceIntent
from src.backend.domain.runtime_presence_issuance import PresenceIssuanceStatus
from src.backend.services.contracts.runtime_client import MachineTlsTransport, PreparedRuntimeRequest, RuntimeRequestEncoder
from src.backend.services.contracts.runtime_journal import RuntimeJournal
from src.backend.services.models.runtime_presence import (
    HeartbeatClientReceipt, HeartbeatClientRecovery, PresenceChallengeView, PresenceIssuanceInput,
    PresenceObservation, SignedPresenceHeartbeat, SignedPresenceRecovery,
)
from src.backend.services.models.runtime_sessions import FenceView, decode_256, encode_256
from src.backend.services.runtime_client import _response, _unique

_CHALLENGE = "/runtime/v1/challenges"
_HEARTBEAT = "/runtime/v1/heartbeats"
_RECOVER = "/runtime/v1/heartbeats/recover"
_BINDING_KEYS = {
    "installation_uid", "authority_epoch", "audience", "runtime_uid", "authentication_key_uid",
    "machine_uid", "machine_certificate_uid", "association_uid", "integration_uid", "operation_uid",
    "session_uid", "session_fence",
}


def _presence_response(wire, model):
    """Treat only the explicit and bounded presence 429 as a transient hold."""
    if wire.status == 429 and 0 < len(wire.body) <= 128:
        try:
            payload = json.loads(wire.body.decode("utf-8"), object_pairs_hook=_unique)
        except (ValueError, TypeError, RecursionError):
            pass
        else:
            if payload == {"code": "presence_rate_limited"}:
                raise RuntimePresenceRateLimitedError("Runtime presence temporarily rate limited")
    return _response(wire, model)


class RuntimeHeartbeatClient:
    """Persist each uncertainty boundary and never resend an already signed mutation."""

    def __init__(self, *, scope, origin: str, machine_fingerprint: str, journal: RuntimeJournal,
                 transport: MachineTlsTransport, encoder: RuntimeRequestEncoder) -> None:
        """Inject exact bound context and the owned secure channels."""
        self._scope, self._origin, self._machine = scope, origin, machine_fingerprint
        self._journal, self._transport, self._encoder = journal, transport, encoder

    async def _state(self, deadline: float) -> RuntimeJournalState:
        """Require a confirmed bound Session; absent data does not create new authority."""
        state = await self._journal.load(self._scope, deadline=deadline)
        if (state is None or state.binding != self._scope or self._scope.integration_uid is None
                or state.phase is not RuntimeAttemptPhase.SESSION_CONFIRMED or state.pending_execution is not None
                or state.original is None or state.confirmed_execution is None):
            raise RuntimeJournalHeldError("Confirmed bound heartbeat journal required")
        return state

    async def _save(self, state: RuntimeJournalState, deadline: float, **changes) -> RuntimeJournalState:
        """Compare and persist the observation/intent or transition before further I/O."""
        updated = replace(state, revision=state.revision+1, **changes)
        await self._journal.save(updated, expected_revision=state.revision, deadline=deadline)
        return updated

    def _first(self, state: RuntimeJournalState, observation: PresenceObservation) -> PresenceAttempt:
        """Freeze the one allowed next parent and authenticated observation bytes."""
        original, execution = state.original, state.confirmed_execution
        identity = self._scope.binding
        if isinstance(identity, EnrollmentTarget):
            if state.enrollment_key_uid is None:
                raise RuntimeJournalHeldError("Confirmed Runtime enrollment key required")
            identity = identity.bind_key(state.enrollment_key_uid)
        intent = PresenceIntent(original.session_uid, state.last_closed_intent_number + 1)
        if observation.sequence != state.heartbeat_sequence + 1:
            raise RuntimeClientProtocolError("Heartbeat observation sequence is not next")
        typed = PresenceIssuanceInput(
            purpose="heartbeat", installation_uid=self._scope.installation_uid, authority_epoch=self._scope.authority_epoch,
            audience=self._scope.audience, runtime_uid=identity.runtime_uid, authentication_key_uid=identity.authentication_key_uid,
            machine_uid=identity.machine_uid, machine_certificate_uid=identity.machine_certificate_uid,
            association_uid=identity.association_uid, integration_uid=self._scope.integration_uid,
            operation_uid=original.operation_uid, session_uid=original.session_uid,
            session_fence=FenceView(authority_epoch=original.authority_epoch, counter=original.fence_counter),
            execution_verifier=encode_256(sha256(execution.execution_secret).digest()),
            intent_number=intent.number, intent_uid=str(intent.uid), expected_sequence=state.heartbeat_sequence,
            proposed_sequence=observation.sequence, sample_uid=observation.sample_uid, recovery_number=None, recovery_uid=None,
        )
        return PresenceAttempt(intent, HeartbeatAttemptPhase.INTENT_PREPARED, typed.expected_sequence,
            observation.sample_uid, typed.fingerprint(), typed.model_dump_json().encode(), observation.model_dump_json().encode())

    def _parent(self, attempt: PresenceAttempt) -> PresenceIssuanceInput:
        """Decode exact persisted parent bytes and verify their redundant protected identity."""
        data = PresenceIssuanceInput.model_validate_json(attempt.issuance_body)
        if (data.fingerprint() != attempt.issuance_fingerprint or data.intent_uid != str(attempt.intent.uid)
                or data.sample_uid != attempt.observation_sample_uid or data.expected_sequence != attempt.expected_sequence):
            raise RuntimeJournalHeldError("Unexpected protected heartbeat intent")
        return data

    async def _challenge(self, data: PresenceIssuanceInput, body: bytes, deadline: float) -> PresenceChallengeView:
        """Verify exact response echo, nonce and original interval before any signature."""
        request = PreparedRuntimeRequest("POST", self._origin+_CHALLENGE, body, (("Content-Type","application/json"),))
        view = _presence_response(await self._transport.send(request, deadline=deadline), PresenceChallengeView)
        facts = view.model_dump(exclude={"status", "request_fingerprint", "challenge_uid", "nonce", "issued_at", "expires_at"})
        if facts != data.model_dump() or view.request_fingerprint != data.fingerprint():
            raise RuntimeClientProtocolError("Heartbeat challenge differs from its protected intent")
        if view.status is PresenceIssuanceStatus.ISSUED:
            if (view.challenge_uid is None or view.issued_at is None or view.expires_at is None
                    or not 0 < view.expires_at - view.issued_at <= 60):
                raise RuntimeClientProtocolError("Invalid heartbeat proof interval")
            try:
                decode_256(view.nonce)
            except ValueError:
                raise RuntimeClientProtocolError("Invalid heartbeat proof nonce") from None
        elif view.nonce is not None:
            raise RuntimeClientProtocolError("A terminal challenge cannot carry a nonce")
        return view

    async def pulse(self, observation: PresenceObservation | None, *, deadline: float,
                    observation_received_at: float | None = None) -> RuntimeJournalState:
        """Issue exact unsigned bytes and attempt one signed mutation only.

        Args:
            observation: Fresh report for a new intent; never replaces queued data.
            deadline: Existing absolute deadline for all journal and transport calls.
            observation_received_at: Optional same-process monotonic time when the
                adapter received this already-aged envelope, before setup awaits.
                Only used for a newly prepared intent, never a persisted retry.

        Returns:
            The authoritative journal state after this one transition.
        """
        entered_at = monotonic()
        age_anchor = entered_at if observation_received_at is None else observation_received_at
        state = await self._state(deadline)
        attempt = state.pending_heartbeat
        prepared_here = attempt is None
        if attempt is None:
            if observation is None:
                raise RuntimeJournalHeldError("Fresh heartbeat observation required")
            attempt = self._first(state, observation)
            state = await self._save(state, deadline, pending_heartbeat=attempt)
        if attempt.phase in (HeartbeatAttemptPhase.MUTATION_UNCERTAIN, HeartbeatAttemptPhase.RECOVERY_ISSUANCE_UNCERTAIN):
            raise RuntimeJournalHeldError("Signed heartbeat must be reconciled")
        data = self._parent(attempt)
        attempt = replace(attempt, phase=HeartbeatAttemptPhase.ISSUANCE_UNCERTAIN)
        state = await self._save(state, deadline, pending_heartbeat=attempt)
        proof = await self._challenge(data, attempt.issuance_body, deadline)
        if proof.status is not PresenceIssuanceStatus.ISSUED:
            return await self._save(state, deadline, pending_heartbeat=replace(
                attempt, phase=HeartbeatAttemptPhase.RECOVERY_ISSUANCE_UNCERTAIN,
            ))
        observation = PresenceObservation.model_validate_json(attempt.observation_body)
        elapsed = monotonic() - age_anchor
        # A reopened/already queued envelope has no trustworthy local age anchor.
        # Keep its sample identity and facts but send no fresh evidence from it.
        try:
            age_is_known = prepared_here and age_anchor <= entered_at and elapsed >= 0
            aged = observation.with_elapsed_age(ceil(elapsed * 1000) if age_is_known else None)
        except ValidationError:
            # If wider age values exceed the existing envelope limit, reconcile
            # this exact intent without signing an observation we cannot age.
            return await self._save(state, deadline, pending_heartbeat=replace(
                attempt, phase=HeartbeatAttemptPhase.RECOVERY_ISSUANCE_UNCERTAIN,
            ))
        request = SignedPresenceHeartbeat(**data.model_dump(exclude={"sample_uid"}),
                                           challenge_uid=proof.challenge_uid, observation=aged)
        attempt = replace(attempt, phase=HeartbeatAttemptPhase.MUTATION_UNCERTAIN, challenge_uid=proof.challenge_uid,
                          nonce=proof.nonce, signature_issued_at=proof.issued_at, signature_expires_at=proof.expires_at)
        state = await self._save(state, deadline, pending_heartbeat=attempt)
        wire = await self._signed(state, data, proof, request.model_dump_json().encode(), _HEARTBEAT, deadline)
        return await self._accept(state, data, _presence_response(wire, HeartbeatClientReceipt), deadline)

    async def _signed(self, state, data, proof, raw, path, deadline):
        """Prepare and send only the exact original proof and execution secret."""
        prepared = await self._encoder.prepare(
            path=path, body=raw, runtime_uid=str(data.runtime_uid), machine_fingerprint=self._machine,
            key_id=str(data.authentication_key_uid), nonce=proof.nonce, issued_at=proof.issued_at,
            expires_at=proof.expires_at, execution_secret=state.confirmed_execution.execution_secret, deadline=deadline,
        )
        return await self._transport.send(prepared, deadline=deadline)

    async def _accept(self, state, parent, receipt, deadline):
        """Persist only a binding-identical acceptance of the original pending pulse."""
        receipt_mark = str(receipt.intent_uid)
        if (receipt.model_dump(include=_BINDING_KEYS) != parent.model_dump(include=_BINDING_KEYS)
                or receipt_mark != parent.intent_uid or receipt.intent_number != parent.intent_number
                or receipt.sequence != parent.proposed_sequence or receipt.sample_uid != parent.sample_uid
                or receipt.request_fingerprint != parent.fingerprint()
                or receipt.current_lease_expires_at - receipt.accepted_at != timedelta(seconds=60)
                or receipt.participation_mode not in ("normal", "draining")
                or state.current_lease_expires_at is not None and receipt.current_lease_expires_at < state.current_lease_expires_at):
            raise RuntimeClientProtocolError("Unmatched heartbeat receipt")
        return await self._save(state, deadline, heartbeat_sequence=receipt.sequence,
                                last_closed_intent_number=parent.intent_number,
                                current_lease_expires_at=receipt.current_lease_expires_at, pending_heartbeat=None)

    async def recover(self, *, deadline: float) -> RuntimeJournalState:
        """Use a stable recovery child; ask for another only after the last is terminal."""
        state = await self._state(deadline)
        attempt = state.pending_heartbeat
        if attempt is None or attempt.phase not in (
            HeartbeatAttemptPhase.MUTATION_UNCERTAIN, HeartbeatAttemptPhase.RECOVERY_ISSUANCE_UNCERTAIN,
        ):
            raise RuntimeJournalHeldError("No signed heartbeat uncertainty to reconcile")
        parent = self._parent(attempt)
        if attempt.intent.recovery_number is None:
            attempt = replace(attempt, intent=replace(attempt.intent, recovery_number=1),
                              phase=HeartbeatAttemptPhase.RECOVERY_ISSUANCE_UNCERTAIN)
            state = await self._save(state, deadline, pending_heartbeat=attempt)
        data = PresenceIssuanceInput(**parent.model_dump(exclude={"purpose", "recovery_number", "recovery_uid"}),
            purpose="heartbeat_recovery", recovery_number=attempt.intent.recovery_number,
            recovery_uid=str(attempt.intent.recovery_uid))
        proof = await self._challenge(data, data.model_dump_json().encode(), deadline)
        if proof.status is not PresenceIssuanceStatus.ISSUED:
            next_intent = replace(attempt.intent, recovery_number=attempt.intent.recovery_number + 1)
            return await self._save(state, deadline, pending_heartbeat=replace(attempt, intent=next_intent))
        request = SignedPresenceRecovery(**data.model_dump(), challenge_uid=proof.challenge_uid)
        wire = await self._signed(state, data, proof, request.model_dump_json().encode(), _RECOVER, deadline)
        reply = _presence_response(wire, HeartbeatClientRecovery)
        if reply.closed_intent_number != parent.intent_number:
            raise RuntimeClientProtocolError("Recovery did not close the original pending intent")
        if reply.outcome == "accepted" and reply.receipt is not None:
            return await self._accept(state, parent, reply.receipt, deadline)
        if reply.outcome == "not_accepted" and reply.receipt is None:
            return await self._save(state, deadline, last_closed_intent_number=parent.intent_number, pending_heartbeat=None)
        raise RuntimeJournalHeldError("Original heartbeat outcome unavailable")
