"""Validate the strict typed input to a presence challenge."""

from hashlib import sha256
import json
from typing import Annotated, Literal, Self

from pydantic import Field, model_validator

from src.backend.domain.runtime_presence import PresenceIntent
from src.backend.services.models.runtime_sessions import (
    Counter,
    Epoch,
    FenceView,
    SessionBindingInput,
    Uid,
    decode_256,
)

TransientUid = Annotated[str, Field(strict=True, min_length=36, max_length=36)]
Verifier = Annotated[str, Field(strict=True, min_length=43, max_length=43, repr=False)]


class PresenceIssuanceInput(SessionBindingInput):
    """Require exact authority, intent, sequence, and explicit recovery fields.

    Validation checks the typed shape and internal agreement, not database
    authority. The API decoder must separately reject duplicate JSON keys.
    """

    purpose: Literal["heartbeat", "heartbeat_recovery"]
    installation_uid: Uid
    integration_uid: Uid
    operation_uid: Uid
    session_uid: Uid
    session_fence: FenceView
    execution_verifier: Verifier
    intent_number: Epoch
    intent_uid: TransientUid
    expected_sequence: Counter
    proposed_sequence: Epoch
    sample_uid: Uid
    recovery_number: Epoch | None
    recovery_uid: TransientUid | None

    @model_validator(mode="after")
    def validate_echo(self) -> Self:
        """Check exact derivations, strict verifier form and fence/sequence agreement."""
        decode_256(self.execution_verifier)
        if self.session_fence.authority_epoch != self.authority_epoch or self.session_fence.counter < 1:
            raise ValueError("Invalid current Session fence")
        if self.proposed_sequence != self.expected_sequence + 1:
            raise ValueError("Invalid heartbeat sequence")
        intent = self.native_intent()
        if self.intent_uid != str(intent.uid):
            raise ValueError("Invalid heartbeat intent identity")
        if self.purpose == "heartbeat":
            if self.recovery_number is not None or self.recovery_uid is not None:
                raise ValueError("Unexpected recovery identity")
        elif intent.recovery_uid is None or self.recovery_uid != str(intent.recovery_uid):
            raise ValueError("Invalid heartbeat recovery identity")
        return self

    def native_intent(self) -> PresenceIntent:
        """Return the transient native intent without credential information."""
        return PresenceIntent(self.session_uid, self.intent_number, self.recovery_number)

    def fingerprint(self, *, parent: bool = False) -> str:
        """Hash the approved typed array, optionally identifying the original parent.

        This is idempotency identification, not signature authentication.
        """
        purpose = "heartbeat" if parent else self.purpose
        recovery_number = None if parent else self.recovery_number
        recovery_uid = None if parent else self.recovery_uid
        ordered: tuple[str | int | None, ...] = (
            "lighthouse-presence-issuance-v1", purpose, str(self.installation_uid),
            self.authority_epoch, self.audience, str(self.runtime_uid), str(self.authentication_key_uid),
            str(self.machine_uid), str(self.machine_certificate_uid), str(self.association_uid),
            str(self.integration_uid), str(self.operation_uid), str(self.session_uid),
            self.session_fence.authority_epoch, self.session_fence.counter, self.execution_verifier,
            self.intent_number, self.intent_uid, self.expected_sequence, self.proposed_sequence,
            str(self.sample_uid), recovery_number, recovery_uid,
        )
        canonical = json.dumps(ordered, ensure_ascii=True, separators=(",", ":"), allow_nan=False)
        return sha256(canonical.encode("ascii")).hexdigest()
