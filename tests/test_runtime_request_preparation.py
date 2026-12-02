"""Check standards-backed Runtime signing with ephemeral software fixtures only."""

from datetime import UTC, datetime
from hashlib import sha256
import unittest
from uuid import uuid4

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature

from src.backend.domain.errors.runtime_client import RuntimeClientProtocolError
from src.backend.domain.errors.runtime_proof import RuntimeProofError
from src.backend.infrastructure.adapters.runtime_request_preparation import RuntimeRequestPreparation
from src.backend.infrastructure.adapters.runtime_signatures import RuntimeSignatureVerifier, RuntimeWireRequest
from src.backend.services.contracts.runtime_client import RuntimePublicKey
from src.backend.services.models.runtime_sessions import encode_256


class _DisposableSigner:
    """Provide a software key in the test process, not a custody implementation."""

    def __init__(self) -> None:
        self._key = ec.generate_private_key(ec.SECP256R1())
        self.calls = 0

    async def public_key(self, *, deadline: float) -> RuntimePublicKey:
        spki = self._key.public_key().public_bytes(
            serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo,
        )
        return RuntimePublicKey(spki, sha256(spki).hexdigest())

    async def sign(self, signature_base: bytes, *, deadline: float) -> bytes:
        self.calls += 1
        r, s = decode_dss_signature(self._key.sign(signature_base, ec.ECDSA(hashes.SHA256())))
        return r.to_bytes(32, "big") + s.to_bytes(32, "big")


class RuntimeRequestPreparationTests(unittest.IsolatedAsyncioTestCase):
    """Use the existing verifier to check the exact client bytes and headers."""

    def setUp(self) -> None:
        self.origin = "https://runtime.fixture.invalid:8443"
        self.signer = _DisposableSigner()
        self.codec = RuntimeRequestPreparation(self.origin, self.signer)
        now = int(datetime.now(UTC).timestamp())
        self.args = {
            "path": "/runtime/v1/sessions", "body": b'{"fixed": true}',
            "runtime_uid": str(uuid4()), "machine_fingerprint": "a" * 64, "key_id": str(uuid4()),
            "nonce": encode_256(b"n" * 32), "issued_at": now, "expires_at": now + 30,
            "execution_secret": b"s" * 32, "deadline": 123.0,
        }

    async def test_signs_the_exact_body_and_redacts_proof_material(self) -> None:
        request = await self.codec.prepare(**self.args)
        self.assertIs(request.body, self.args["body"])
        self.assertEqual(request.target, self.origin + self.args["path"])
        self.assertNotIn("Authorization", repr(request))
        self.assertNotIn(encode_256(self.args["execution_secret"]), repr(request))
        key = await self.signer.public_key(deadline=123.0)
        headers = tuple((k.encode(), v.encode()) for k, v in request.headers)
        proof = RuntimeWireRequest(self.args["path"].encode(), request.body, headers)
        verifier = RuntimeSignatureVerifier(self.origin)
        options = dict(key_id=self.args["key_id"], public_spki=key.spki, needs_execution_secret=True)
        verifier.verify(proof, **options)
        with self.assertRaises(RuntimeProofError):
            verifier.verify(RuntimeWireRequest(proof.raw_target, request.body+b" ", headers), **options)

    async def test_rejects_unapproved_target_and_missing_session_secret_before_custody(self) -> None:
        for change in ({"path": "/runtime/v1/sessions?switch=1"}, {"execution_secret": None}):
            with self.subTest(change=change), self.assertRaises(RuntimeClientProtocolError):
                await self.codec.prepare(**(self.args | change))
        self.assertEqual(self.signer.calls, 0)
