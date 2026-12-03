"""Sequence durable Runtime Session intent and read-only recovery without OS dependencies."""

from base64 import b64encode
from dataclasses import replace
from datetime import timedelta
from hashlib import sha256
import json
from secrets import token_bytes
from typing import Annotated, TypeVar
from uuid import UUID, uuid4

from pydantic import AwareDatetime, Field

from src.backend.domain.errors.runtime_client import (
    RuntimeClientProtocolError, RuntimeJournalHeldError, RuntimeTransportUnconfirmedError,
)
from src.backend.domain.runtime_client_attempt import (
    OriginalExecution, RuntimeAttemptPhase, RuntimeExecutionAttempt, RuntimeJournalBinding, RuntimeJournalState,
)
from src.backend.domain.runtime_enrollment import EnrollmentTarget, RuntimeKeyState
from src.backend.domain.runtime_operation import RuntimeOperationOutcome, RuntimeProofPurpose
from src.backend.domain.runtime_session import RuntimeBinding, SessionMode
from src.backend.services.contracts.runtime_client import (
    MachineTlsTransport, PreparedRuntimeRequest, RuntimeRequestEncoder, RuntimeSigner, RuntimeTransportResponse,
)
from src.backend.services.contracts.runtime_journal import RuntimeJournal
from src.backend.services.models.runtime_enrollment import (
    EnrollmentChallengeView, EnrollmentProofInput, EnrollmentResultView, EnrollmentSubmission, SignedEnrollmentInput,
)
from src.backend.services.models.runtime_sessions import (
    Counter, ProtocolModel, SessionChallengeInput, SessionChallengeView, SessionDecisionView, SessionProposalView,
    SignedSessionInput, decode_256, encode_256,
)

_CHALLENGES = "/runtime/v1/challenges"
_SESSIONS = "/runtime/v1/sessions"
_RECOVERY = "/runtime/v1/operations/recover"
_INSPECT = "/runtime/v1/sessions/inspect"

_View = TypeVar("_View", bound=ProtocolModel)


class _ReceivedChallenge(SessionChallengeView):
    """Reject lossy server wire timings and require aware historical instants."""

    nonce: Annotated[str, Field(strict=True, min_length=43, max_length=43, repr=False)]
    issued_at: Counter
    expires_at: Counter
    expected_session_lease_expires_at: AwareDatetime | None = None
    result_lease_expires_at: AwareDatetime | None = None


class _ReceivedDecision(SessionDecisionView):
    """Never coerce a malformed current-authority marker into a Boolean."""

    current: Annotated[bool, Field(strict=True)]
    historical: Annotated[bool, Field(strict=True)] = False


class _ReceivedEnrollment(EnrollmentChallengeView):
    """Require actual bounded integer challenge timestamps on the wire."""

    nonce: Annotated[str, Field(strict=True, min_length=43, max_length=43, repr=False)]
    issued_at: Counter
    expires_at: Counter


def _unique(fields: list[tuple[str, object]]) -> dict[str, object]:
    """Keep duplicate member ambiguity out of received protocol data."""
    result: dict[str, object] = {}
    for key, value in fields:
        if key in result:
            raise ValueError("Duplicate Runtime member")
        result[key] = value
    return result


def _response(reply: RuntimeTransportResponse, model: type[_View], *, status: int = 200) -> _View:
    """Validate bounded response data before using it as any form of evidence."""
    if reply.status >= 500:
        raise RuntimeTransportUnconfirmedError("Runtime outcome unconfirmed")
    if reply.status != status or not 1 <= len(reply.body) <= 32 * 1024:
        raise RuntimeClientProtocolError("Runtime request was not confirmed")
    try:
        return model.model_validate(json.loads(reply.body.decode("utf-8"), object_pairs_hook=_unique))
    except (ValueError, TypeError, RecursionError):
        raise RuntimeClientProtocolError("Invalid Runtime protocol response") from None


class RuntimeClientSessions:
    """Journal exact bytes/identity before any mutation and reconcile after uncertainty."""

    def __init__(
        self, *, origin: str, scope: RuntimeJournalBinding, machine_fingerprint: str,
        journal: RuntimeJournal, transport: MachineTlsTransport, encoder: RuntimeRequestEncoder,
    ) -> None:
        """Require the explicitly fixed already admitted installation and local channels."""
        self._origin, self._scope, self._machine = origin, scope, machine_fingerprint
        self._journal, self._transport, self._encoder = journal, transport, encoder

    def _binding(self) -> dict:
        """Return only well-known public keys belonging to the configured Runtime."""
        binding = self._bound_identity
        return dict(runtime_uid=binding.runtime_uid, authentication_key_uid=binding.authentication_key_uid,
                    machine_uid=binding.machine_uid, machine_certificate_uid=binding.machine_certificate_uid,
                    association_uid=binding.association_uid, authority_epoch=self._scope.authority_epoch,
                    audience=self._scope.audience, integration_uid=self._scope.integration_uid)

    async def _save(self, state: RuntimeJournalState, *, deadline: float, **changes) -> RuntimeJournalState:
        """CAS the exact previous state and wait for its native readback."""
        next_state = replace(state, revision=state.revision+1, **changes)
        await self._journal.save(next_state, expected_revision=state.revision, deadline=deadline)
        return next_state

    async def _load(self, *, deadline: float) -> RuntimeJournalState:
        """Hold on absent or wrong scope; this service never recreates a missing journal."""
        state = await self._journal.load(self._scope, deadline=deadline)
        if state is None or state.binding != self._scope:
            raise RuntimeJournalHeldError("Exact Runtime journal required")
        selection = self._scope.binding
        if isinstance(selection, RuntimeBinding):
            if state.enrollment_key_uid not in (None, selection.authentication_key_uid):
                raise RuntimeJournalHeldError("Inconsistent recorded enrollment key")
            self._bound_identity = selection
        else:
            if state.enrollment_key_uid is None:
                raise RuntimeJournalHeldError("Runtime enrollment is not recorded")
            self._bound_identity = selection.bind_key(state.enrollment_key_uid)
        return state

    async def _challenge(
        self, purpose: RuntimeProofPurpose, attempt: RuntimeExecutionAttempt, *,
        deadline: float, session_uid: UUID | None = None,
    ) -> SessionChallengeView:
        """Get a fresh challenge and verify all returned correlation, time, and nonce fields."""
        intent = SessionChallengeInput(**self._binding(), purpose=purpose, operation_uid=attempt.uid,
            session_uid=session_uid, execution_verifier=encode_256(sha256(attempt.execution_secret).digest()))
        request = PreparedRuntimeRequest(
            "POST", self._origin + _CHALLENGES, intent.model_dump_json().encode("utf-8"),
            (("Content-Type", "application/json"),),
        )
        reply = _response(await self._transport.send(request, deadline=deadline), _ReceivedChallenge)
        if (reply.purpose is not purpose or reply.operation_uid != attempt.uid
                or (reply.runtime_uid, reply.authentication_key_uid, reply.machine_certificate_uid,
                    reply.association_uid, reply.audience)
                != (intent.runtime_uid, intent.authentication_key_uid, intent.machine_certificate_uid,
                    intent.association_uid, intent.audience)
                or reply.current_fence.authority_epoch != self._scope.authority_epoch
                or reply.integration_uid != self._scope.integration_uid
                or not 0 < reply.expires_at - reply.issued_at <= 60):
            raise RuntimeClientProtocolError("Mismatched Runtime Session challenge")
        try:
            decode_256(reply.nonce)
        except ValueError:
            raise RuntimeClientProtocolError("Invalid Runtime Session nonce") from None
        return reply

    @staticmethod
    def _proposal(value: SessionChallengeView) -> SessionProposalView:
        """Require the complete one-step server proposal and no recovered result."""
        old, new = value.expected_fence, value.proposed_fence
        if (old is None or new is None or value.proposed_session_uid is None
                or old.authority_epoch != new.authority_epoch or new.counter != old.counter + 1
                or old != value.current_fence
                or (value.expected_session_uid is None) != (value.expected_session_lease_expires_at is None)
                or any(x is not None for x in (value.result_session_uid, value.result_fence, value.result_lease_expires_at))):
            raise RuntimeClientProtocolError("Invalid Runtime Session proposal")
        return SessionProposalView(
            expected_session_uid=value.expected_session_uid,
            expected_session_lease_expires_at=value.expected_session_lease_expires_at,
            expected_fence=old, proposed_session_uid=value.proposed_session_uid, proposed_fence=new,
        )

    @staticmethod
    def _read_challenge(value: SessionChallengeView) -> None:
        """Require a read-only challenge with either an exact result or no result."""
        historical = (value.result_session_uid, value.result_fence, value.result_lease_expires_at)
        if (any(x is not None for x in (value.expected_session_uid, value.expected_session_lease_expires_at,
                                       value.expected_fence, value.proposed_session_uid, value.proposed_fence))
                or (any(x is None for x in historical) and any(x is not None for x in historical))):
            raise RuntimeClientProtocolError("Unexpected Runtime recovery proposal")

    async def _exchange(
        self, path: str, proof: SessionChallengeView, attempt: RuntimeExecutionAttempt, *,
        deadline: float, proposal: SessionProposalView | None = None,
    ) -> SessionDecisionView:
        """Sign and send exactly once; the caller has already journaled any mutation."""
        mode = {
            RuntimeProofPurpose.SESSION_CREATE: "create",
            RuntimeProofPurpose.SESSION_REPLACEMENT_PROPOSAL: "prepare-replacement",
            RuntimeProofPurpose.SESSION_REPLACE: "replace",
        }.get(proof.purpose)
        data = SignedSessionInput(**self._binding(), purpose=proof.purpose, operation_uid=attempt.uid,
                                  challenge_uid=proof.challenge_uid, proposal=proposal,
                                  mode=mode, session_uid=proof.result_session_uid, session_fence=proof.result_fence)
        request = await self._encoder.prepare(
            path=path, body=data.model_dump_json().encode("utf-8"), runtime_uid=str(data.runtime_uid),
            machine_fingerprint=self._machine, key_id=str(data.authentication_key_uid), nonce=proof.nonce,
            issued_at=proof.issued_at, expires_at=proof.expires_at,
            execution_secret=attempt.execution_secret, deadline=deadline,
        )
        wire = await self._transport.send(request, deadline=deadline)
        if proof.purpose is RuntimeProofPurpose.SESSION_REPLACEMENT_PROPOSAL:
            return _response(wire, _ReceivedDecision, status=202)
        if proof.purpose is RuntimeProofPurpose.OPERATION_RECOVERY:
            reply = _response(wire, _ReceivedDecision, status=202 if wire.status == 202 else 200)
            if (wire.status == 202) != (reply.outcome is None):
                raise RuntimeClientProtocolError("Ambiguous Session recovery outcome")
            return reply
        if wire.status == 409 and proof.purpose in (RuntimeProofPurpose.SESSION_CREATE, RuntimeProofPurpose.SESSION_REPLACE):
            reply = _response(wire, _ReceivedDecision, status=409)
            if reply.outcome is not RuntimeOperationOutcome.STALE:
                raise RuntimeClientProtocolError("Unexpected Session conflict result")
            return reply
        return _response(wire, _ReceivedDecision)

    def _original(self, reply: SessionDecisionView, attempt: RuntimeExecutionAttempt) -> OriginalExecution:
        """Check a claimed original result against the saved immutable proposal and scope."""
        result, proposal = reply.session, attempt.proposal
        binding = self._bound_identity
        if (reply.outcome is not RuntimeOperationOutcome.COMMITTED or result is None or proposal is None
                or reply.proposal is not None or reply.proposal_operation_uid is not None
                or result.operation_uid != attempt.uid or result.uid != proposal.proposed_session_uid
                or result.integration_uid != self._scope.integration_uid
                or result.fence.native_fence() != proposal.proposed_fence
                or result.lease_expires_at - result.created_at != timedelta(seconds=60)
                or (result.runtime_uid, result.authentication_key_uid, result.machine_uid,
                    result.machine_certificate_uid, result.association_uid)
                != (binding.runtime_uid, binding.authentication_key_uid, binding.machine_uid,
                    binding.machine_certificate_uid, binding.association_uid)):
            raise RuntimeClientProtocolError("Runtime result does not match the saved attempt")
        return OriginalExecution(result.uid, result.operation_uid, result.fence.authority_epoch,
                                 result.fence.counter, result.created_at, result.lease_expires_at)

    async def create(self, *, deadline: float) -> RuntimeJournalState:
        """Start one deliberately requested execution; unresolved attempts are recovery-only."""
        state = await self._load(deadline=deadline)
        if (state.phase not in (RuntimeAttemptPhase.ENROLLMENT_INCOMPLETE, RuntimeAttemptPhase.ENROLLED)
                or state.pending_execution is not None
                or state.confirmed_execution is not None or state.original is not None):
            raise RuntimeJournalHeldError("Runtime creation requires an unused prepared journal")
        attempt = RuntimeExecutionAttempt(uuid4(), SessionMode.CREATE, token_bytes(32))
        state = await self._save(state, deadline=deadline, phase=RuntimeAttemptPhase.CREATE_PREPARED,
                                 pending_execution=attempt)
        challenge = await self._challenge(RuntimeProofPurpose.SESSION_CREATE, attempt, deadline=deadline)
        proposal = self._proposal(challenge)
        attempt = replace(attempt, proposal=proposal.native_proposal())
        state = await self._save(state, deadline=deadline, phase=RuntimeAttemptPhase.CREATE_UNCERTAIN,
                                 pending_execution=attempt)
        result = await self._exchange(_SESSIONS, challenge, attempt, deadline=deadline, proposal=proposal)
        return await self._confirm(state, attempt, result, deadline=deadline)

    async def prepare_replacement(self, *, deadline: float) -> SessionDecisionView:
        """Request one non-authoritative proposal for explicit Owner review."""
        state = await self._load(deadline=deadline)
        original = state.original
        if (state.phase is not RuntimeAttemptPhase.SESSION_CONFIRMED or original is None
                or state.pending_execution is not None or state.pending_heartbeat is not None):
            raise RuntimeJournalHeldError("Replacement requires a confirmed execution")
        attempt = RuntimeExecutionAttempt(uuid4(), SessionMode.REPLACE, token_bytes(32))
        state = await self._save(state, deadline=deadline, phase=RuntimeAttemptPhase.REPLACEMENT_PREPARED,
                                 pending_execution=attempt)
        challenge = await self._challenge(RuntimeProofPurpose.SESSION_REPLACEMENT_PROPOSAL, attempt,
                                          deadline=deadline, session_uid=original.session_uid)
        proposal = self._proposal(challenge)
        self._require_replacement_slot(proposal, original)
        attempt = replace(attempt, proposal=proposal.native_proposal())
        state = await self._save(state, deadline=deadline, phase=RuntimeAttemptPhase.REPLACEMENT_PROPOSAL_UNCERTAIN,
                                 pending_execution=attempt)
        result = await self._exchange(_SESSIONS, challenge, attempt, deadline=deadline, proposal=proposal)
        if (result.outcome is not None or result.session is not None or result.current
                or result.proposal_operation_uid != attempt.uid or result.proposal != proposal):
            raise RuntimeClientProtocolError("Invalid Runtime replacement proposal receipt")
        await self._save(state, deadline=deadline, phase=RuntimeAttemptPhase.REPLACEMENT_AWAITING_OWNER)
        return result

    async def activate_replacement(self, *, deadline: float) -> RuntimeJournalState:
        """Activate only the exact journaled proposal after the backend confirms Owner approval."""
        state = await self._load(deadline=deadline)
        attempt, original = state.pending_execution, state.original
        if (state.phase is not RuntimeAttemptPhase.REPLACEMENT_AWAITING_OWNER
                or attempt is None or attempt.proposal is None or original is None):
            raise RuntimeJournalHeldError("No exact replacement proposal awaiting Owner approval")
        challenge = await self._challenge(RuntimeProofPurpose.SESSION_REPLACE, attempt,
                                          deadline=deadline, session_uid=original.session_uid)
        proposal = self._proposal(challenge)
        self._require_replacement_slot(proposal, original)
        if proposal.native_proposal() != attempt.proposal:
            raise RuntimeClientProtocolError("Owner replacement proposal changed")
        state = await self._save(state, deadline=deadline, phase=RuntimeAttemptPhase.REPLACEMENT_UNCERTAIN)
        result = await self._exchange(_SESSIONS, challenge, attempt, deadline=deadline, proposal=proposal)
        return await self._confirm(state, attempt, result, deadline=deadline)

    @staticmethod
    def _require_replacement_slot(proposal: SessionProposalView, original: OriginalExecution) -> None:
        """Match the exact original slot and fence, never silently rebase a different Session."""
        if (proposal.expected_session_uid != original.session_uid
                or proposal.expected_fence.authority_epoch != original.authority_epoch
                or proposal.expected_fence.counter != original.fence_counter):
            raise RuntimeClientProtocolError("Runtime replacement source changed")

    async def _confirm(
        self, state: RuntimeJournalState, attempt: RuntimeExecutionAttempt, result: SessionDecisionView,
        *, deadline: float,
    ) -> RuntimeJournalState:
        """Save an exact outcome or leave uncertainty in place for signed recovery."""
        if (result.outcome in (RuntimeOperationOutcome.STALE, RuntimeOperationOutcome.REVOKED,
                               RuntimeOperationOutcome.EXPIRED)
                and result.session is None and not result.current
                and result.proposal is None and result.proposal_operation_uid is None):
            phase = {RuntimeOperationOutcome.STALE: RuntimeAttemptPhase.FAILED,
                     RuntimeOperationOutcome.REVOKED: RuntimeAttemptPhase.REVOKED,
                     RuntimeOperationOutcome.EXPIRED: RuntimeAttemptPhase.EXPIRED}[result.outcome]
            return await self._save(state, deadline=deadline, phase=phase)
        original = self._original(result, attempt)
        return await self._save(
            state, deadline=deadline, phase=RuntimeAttemptPhase.SESSION_CONFIRMED if result.current
            else RuntimeAttemptPhase.EXPIRED, pending_execution=None, confirmed_execution=attempt,
            original=original, current_lease_expires_at=original.original_lease_expires_at if result.current else None,
            heartbeat_sequence=0, last_closed_intent_number=0, pending_heartbeat=None,
        )

    async def recover(self, *, deadline: float) -> RuntimeJournalState:
        """Use the saved identity and a new signed read; never repeat a create mutation."""
        state = await self._load(deadline=deadline)
        attempt = state.pending_execution
        if attempt is None or state.phase not in (RuntimeAttemptPhase.CREATE_PREPARED, RuntimeAttemptPhase.CREATE_UNCERTAIN,
                                                   RuntimeAttemptPhase.REPLACEMENT_PREPARED,
                                                   RuntimeAttemptPhase.REPLACEMENT_PROPOSAL_UNCERTAIN,
                                                   RuntimeAttemptPhase.REPLACEMENT_UNCERTAIN):
            raise RuntimeJournalHeldError("No unresolved Runtime Session to recover")
        proof = await self._challenge(RuntimeProofPurpose.OPERATION_RECOVERY, attempt, deadline=deadline)
        self._read_challenge(proof)
        result = await self._exchange(_RECOVERY, proof, attempt, deadline=deadline)
        if result.outcome is None:
            if (result.session is not None or result.current or result.proposal is not None
                    or result.proposal_operation_uid is not None):
                raise RuntimeClientProtocolError("Invalid unresolved Runtime outcome")
            return state
        if result.session is not None and (proof.result_session_uid != result.session.uid
                or proof.result_fence != result.session.fence or proof.result_lease_expires_at != result.session.lease_expires_at):
            raise RuntimeClientProtocolError("Mismatched recovered Runtime receipt")
        return await self._confirm(state, attempt, result, deadline=deadline)

    async def inspect(self, *, deadline: float) -> OriginalExecution:
        """Confirm the already journaled current Session without extending its lease."""
        state = await self._load(deadline=deadline)
        if state.phase is not RuntimeAttemptPhase.SESSION_CONFIRMED or state.pending_execution is not None:
            raise RuntimeJournalHeldError("Runtime current inspection requires a confirmed execution")
        original, attempt = state.original, state.confirmed_execution
        if original is None or attempt is None:
            raise RuntimeJournalHeldError("Incomplete Runtime execution descriptor")
        proof = await self._challenge(RuntimeProofPurpose.SESSION_INSPECT, attempt, deadline=deadline,
                                      session_uid=original.session_uid)
        self._read_challenge(proof)
        if (proof.result_session_uid != original.session_uid or proof.result_fence is None
                or proof.result_fence.authority_epoch != original.authority_epoch
                or proof.result_fence.counter != original.fence_counter
                or proof.result_lease_expires_at != original.original_lease_expires_at):
            raise RuntimeClientProtocolError("Runtime inspection changed the original descriptor")
        decision = await self._exchange(_INSPECT, proof, attempt, deadline=deadline)
        if not decision.current or self._original(decision, attempt) != original:
            raise RuntimeClientProtocolError("Runtime inspection did not establish current authority")
        projection = decision.current_presence
        if self._scope.integration_uid is not None:
            if (projection is None or projection.lease_expires_at < original.original_lease_expires_at
                    or projection.heartbeat_sequence < state.heartbeat_sequence
                    or projection.closed_intent_number < state.last_closed_intent_number):
                raise RuntimeClientProtocolError("Invalid current Session projection")
            await self._save(
                state, deadline=deadline, current_lease_expires_at=projection.lease_expires_at,
                heartbeat_sequence=projection.heartbeat_sequence, last_closed_intent_number=projection.closed_intent_number,
            )
        elif projection is not None:
            raise RuntimeClientProtocolError("Unexpected current presence projection on a legacy Session")
        return original


class RuntimeClientEnrollment:
    """Journal and reconcile one operator-authorized enrollment without retaining its grant."""

    def __init__(
        self, *, origin: str, scope: RuntimeJournalBinding, machine_fingerprint: str,
        journal: RuntimeJournal, transport: MachineTlsTransport, encoder: RuntimeRequestEncoder,
        signer: RuntimeSigner,
    ) -> None:
        """Pin the pre-assignment identity to the selected public key, never a placeholder UUID."""
        if not isinstance(scope.binding, EnrollmentTarget) or scope.runtime_key_fingerprint is None:
            raise RuntimeJournalHeldError("Enrollment requires exact pre-assignment binding")
        self._target, self._fingerprint = scope.binding, scope.runtime_key_fingerprint
        self._origin, self._scope, self._machine = origin, scope, machine_fingerprint
        self._journal, self._transport, self._encoder, self._signer = journal, transport, encoder, signer

    async def _load(self, *, deadline: float) -> RuntimeJournalState:
        """Require a preinitialized, correctly bound protected journal."""
        state = await self._journal.load(self._scope, deadline=deadline)
        if state is None or state.binding != self._scope:
            raise RuntimeJournalHeldError("Exact enrollment journal required")
        return state

    async def _save(self, state: RuntimeJournalState, *, deadline: float, **changes) -> RuntimeJournalState:
        """Persist the enrollment stage before attempting the related wire mutation."""
        advanced = replace(state, revision=state.revision+1, **changes)
        await self._journal.save(advanced, expected_revision=state.revision, deadline=deadline)
        return advanced

    def _identity(self) -> dict:
        """Expose only exact public enrollment identity fields."""
        return dict(runtime_uid=self._target.runtime_uid, machine_uid=self._target.machine_uid,
                    machine_certificate_uid=self._target.machine_certificate_uid,
                    association_uid=self._target.association_uid, authority_epoch=self._scope.authority_epoch,
                    audience=self._scope.audience)

    async def start(self, authorization_uid: UUID, credential: str, *, deadline: float) -> RuntimeJournalState:
        """Upload one public candidate with an ephemeral Owner credential; never auto-resubmit."""
        state = await self._load(deadline=deadline)
        if state.phase is not RuntimeAttemptPhase.ENROLLMENT_INCOMPLETE or state.enrollment_operation_uid is not None:
            raise RuntimeJournalHeldError("Enrollment already attempted")
        public = await self._signer.public_key(deadline=deadline)
        if public.fingerprint != self._fingerprint or sha256(public.spki).hexdigest() != self._fingerprint:
            raise RuntimeClientProtocolError("Enrollment public key differs from the protected selection")
        command = EnrollmentSubmission(**self._identity(), operation_uid=uuid4(),
            authorization_uid=authorization_uid, credential=credential, public_spki=b64encode(public.spki).decode("ascii"))
        state = await self._save(state, deadline=deadline, enrollment_operation_uid=command.operation_uid,
                                 phase=RuntimeAttemptPhase.ENROLLMENT_UPLOAD_UNCERTAIN)
        reply = _response(await self._unsigned("/runtime/v1/enrollments", command, deadline=deadline),
                          EnrollmentResultView)
        return await self._record(state, reply, deadline=deadline)

    async def complete(self, *, deadline: float) -> RuntimeJournalState:
        """Sign exactly one candidate activation, preserving uncertainty until read-back."""
        state = await self._load(deadline=deadline)
        if state.phase is not RuntimeAttemptPhase.ENROLLMENT_CANDIDATE:
            raise RuntimeJournalHeldError("No confirmed candidate ready for enrollment proof")
        return await self._prove(state, RuntimeProofPurpose.ENROLLMENT_COMPLETE, deadline=deadline)

    async def recover(self, *, deadline: float) -> RuntimeJournalState:
        """Ask for an original signed result; do not replay upload or activation."""
        state = await self._load(deadline=deadline)
        if state.phase not in (RuntimeAttemptPhase.ENROLLMENT_UPLOAD_UNCERTAIN,
                               RuntimeAttemptPhase.ENROLLMENT_PROOF_UNCERTAIN):
            raise RuntimeJournalHeldError("No enrollment outcome to recover")
        return await self._prove(state, RuntimeProofPurpose.OPERATION_RECOVERY, deadline=deadline)

    async def _unsigned(self, path: str, model: ProtocolModel, *, deadline: float) -> RuntimeTransportResponse:
        """Send exact typed enrollment bytes without persisting the request."""
        return await self._transport.send(PreparedRuntimeRequest(
            "POST", self._origin + path, model.model_dump_json().encode("utf-8"),
            (("Content-Type", "application/json"),),
        ), deadline=deadline)

    async def _prove(
        self, state: RuntimeJournalState, purpose: RuntimeProofPurpose, *, deadline: float,
    ) -> RuntimeJournalState:
        """Verify the exact challenge before signing the fixed activation or read route."""
        if state.enrollment_operation_uid is None:
            raise RuntimeJournalHeldError("Missing original enrollment identity")
        intent = EnrollmentProofInput(**self._identity(), purpose=purpose, fingerprint=self._fingerprint,
                                      operation_uid=state.enrollment_operation_uid)
        challenge = _response(await self._unsigned(_CHALLENGES, intent, deadline=deadline), _ReceivedEnrollment)
        if (challenge.model_dump(exclude={"challenge_uid", "nonce", "issued_at", "expires_at"}) != intent.model_dump()
                or not 0 < challenge.expires_at - challenge.issued_at <= 60):
            raise RuntimeClientProtocolError("Enrollment challenge differs from the protected intent")
        try:
            decode_256(challenge.nonce)
        except ValueError:
            raise RuntimeClientProtocolError("Invalid enrollment challenge") from None
        reading = purpose is RuntimeProofPurpose.OPERATION_RECOVERY
        if not reading:
            state = await self._save(state, deadline=deadline, phase=RuntimeAttemptPhase.ENROLLMENT_PROOF_UNCERTAIN)
        signed = SignedEnrollmentInput(**intent.model_dump(), challenge_uid=challenge.challenge_uid)
        prepared = await self._encoder.prepare(
            path=_RECOVERY if reading else "/runtime/v1/enrollments/complete",
            body=signed.model_dump_json().encode("utf-8"), runtime_uid=str(intent.runtime_uid),
            machine_fingerprint=self._machine, key_id=self._fingerprint, nonce=challenge.nonce,
            issued_at=challenge.issued_at, expires_at=challenge.expires_at, deadline=deadline,
        )
        wire = await self._transport.send(prepared, deadline=deadline)
        reply = _response(wire, EnrollmentResultView, status=202 if reading and wire.status == 202 else 200)
        if reading and (wire.status == 202) != (reply.outcome is None):
            raise RuntimeClientProtocolError("Ambiguous enrollment recovery outcome")
        if not reading and reply.outcome is not RuntimeOperationOutcome.COMMITTED:
            raise RuntimeClientProtocolError("Enrollment activation not confirmed")
        if (state.phase is RuntimeAttemptPhase.ENROLLMENT_PROOF_UNCERTAIN
                and reply.state is RuntimeKeyState.CANDIDATE and reply.outcome is None):
            return state
        return await self._record(state, reply, deadline=deadline)

    async def _record(
        self, state: RuntimeJournalState, reply: EnrollmentResultView, *, deadline: float,
    ) -> RuntimeJournalState:
        """Keep only the checked server-assigned UUID and finite outcome."""
        if (reply.native_target() != self._target or reply.transition_uid is not None
                or reply.transition_state is not None or reply.operation_uid != state.enrollment_operation_uid
                or reply.fingerprint != self._fingerprint
                or state.enrollment_key_uid not in (None, reply.authentication_key_uid)):
            raise RuntimeClientProtocolError("Enrollment result does not match the protected attempt")
        if reply.state is RuntimeKeyState.ACTIVE and reply.outcome is RuntimeOperationOutcome.COMMITTED:
            phase = RuntimeAttemptPhase.ENROLLED
        elif reply.state is RuntimeKeyState.CANDIDATE and reply.outcome is None:
            phase = RuntimeAttemptPhase.ENROLLMENT_CANDIDATE
        elif reply.state is RuntimeKeyState.REVOKED and reply.outcome in (
            RuntimeOperationOutcome.REVOKED, RuntimeOperationOutcome.EXPIRED, RuntimeOperationOutcome.STALE,
        ):
            phase = RuntimeAttemptPhase.REVOKED
        else:
            raise RuntimeClientProtocolError("Unrecognized enrollment result")
        return await self._save(state, deadline=deadline, phase=phase,
                                enrollment_key_uid=reply.authentication_key_uid)
