"""Exercise protected initial enrollment with synthetic one-use input and wire loss."""

from hashlib import sha256
import json
import unittest
from uuid import uuid4

from src.backend.domain.errors.runtime_client import RuntimeJournalHeldError, RuntimeTransportUnconfirmedError
from src.backend.domain.runtime_client_attempt import RuntimeAttemptPhase, RuntimeJournalBinding, RuntimeJournalState
from src.backend.domain.runtime_enrollment import EnrollmentTarget
from src.backend.services.contracts.runtime_client import RuntimePublicKey, RuntimeTransportResponse
from src.backend.services.models.runtime_journal import decode_journal, encode_journal
from src.backend.services.models.runtime_sessions import encode_256
from src.backend.services.runtime_client import RuntimeClientEnrollment
from tests.test_runtime_client_sessions import ORIGIN, _Codec, _Journal


class EnrollmentWire:
    """Synthetic enrollment state; no real key, credential, or network is involved."""

    def __init__(self, journal):
        self.journal = journal
        self.spki = b"s" * 91
        self.fingerprint = sha256(self.spki).hexdigest()
        self.key = uuid4()
        self.uploads = 0
        self.activations = 0
        self.active = False

    async def public_key(self, *, deadline):
        return RuntimePublicKey(self.spki, self.fingerprint)

    async def send(self, request, *, deadline):
        data = json.loads(request.body)
        if request.target.endswith("/challenges"):
            reply = data | {"challenge_uid": str(uuid4()), "nonce": encode_256(b"n" * 32),
                            "issued_at": 100, "expires_at": 110}
            return RuntimeTransportResponse(200, json.dumps(reply).encode())
        if request.target.endswith("/enrollments"):
            self.uploads += 1
            assert self.journal.state.phase is RuntimeAttemptPhase.ENROLLMENT_UPLOAD_UNCERTAIN
            assert str(self.journal.state.enrollment_operation_uid) == data["operation_uid"]
            raise RuntimeTransportUnconfirmedError("Synthetic upload response loss")
        if request.target.endswith("/complete"):
            self.activations += 1
            self.active = True
            assert self.journal.state.phase is RuntimeAttemptPhase.ENROLLMENT_PROOF_UNCERTAIN
            raise RuntimeTransportUnconfirmedError("Synthetic activation response loss")
        reply = {k: data[k] for k in ("runtime_uid", "machine_uid", "machine_certificate_uid",
                                      "association_uid", "operation_uid", "fingerprint")}
        reply |= {"authentication_key_uid": str(self.key), "state": "active" if self.active else "candidate",
                  "outcome": "committed" if self.active else None}
        return RuntimeTransportResponse(200 if self.active else 202, json.dumps(reply).encode())


class RuntimeClientEnrollmentTests(unittest.IsolatedAsyncioTestCase):
    """Recover both lost results without repeating the one-use writes."""

    async def test_upload_and_activation_loss(self):
        journal = _Journal(None)
        transport = EnrollmentWire(journal)
        target = EnrollmentTarget(*(uuid4() for _ in range(4)))
        scoped = RuntimeJournalBinding(uuid4(), 1, "synthetic-audience", target, None, transport.fingerprint)
        journal.state = RuntimeJournalState(1, 1, scoped, RuntimeAttemptPhase.ENROLLMENT_INCOMPLETE)
        client = RuntimeClientEnrollment(origin=ORIGIN, scope=scoped, machine_fingerprint="1" * 64,
                                         journal=journal, transport=transport, encoder=_Codec(), signer=transport)
        credential = encode_256(b"x" * 32)
        with self.assertRaises(RuntimeTransportUnconfirmedError):
            await client.start(uuid4(), credential, deadline=10)
        with self.assertRaises(RuntimeJournalHeldError):
            await client.start(uuid4(), credential, deadline=10)
        self.assertNotIn(credential.encode(), encode_journal(journal.state, scoped))
        proposed = await client.recover(deadline=10)
        self.assertIs(proposed.phase, RuntimeAttemptPhase.ENROLLMENT_CANDIDATE)
        with self.assertRaises(RuntimeTransportUnconfirmedError):
            await client.complete(deadline=10)
        with self.assertRaises(RuntimeJournalHeldError):
            await client.complete(deadline=10)
        enrolled = await client.recover(deadline=10)
        self.assertIs(enrolled.phase, RuntimeAttemptPhase.ENROLLED)
        self.assertEqual(enrolled.enrollment_key_uid, transport.key)
        self.assertEqual(decode_journal(encode_journal(enrolled, scoped), scoped), enrolled)
        self.assertEqual((transport.uploads, transport.activations), (1, 1))
