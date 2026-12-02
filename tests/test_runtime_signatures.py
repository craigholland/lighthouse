"""Verify the bounded Runtime proof profile without manufacturing authority."""
import base64
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from types import SimpleNamespace
import unittest
from uuid import uuid4

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from http_message_signatures import HTTPMessageSigner, MappingKeyResolver

from src.backend.domain.errors.runtime_proof import RuntimeProofError
from src.backend.infrastructure.adapters.runtime_signatures import (
    ALGORITHM, TAG, RuntimeSignatureVerifier, RuntimeWireRequest,
)

ORIGIN = "https://lighthouse.example.invalid:8443"
INSPECT = "/runtime/v1/sessions/inspect"
COMPLETE = "/runtime/v1/enrollments/complete"
COVERAGE = (
    "@method", "@authority", "@target-uri", "content-type", "content-digest",
    "lighthouse-runtime", "lighthouse-machine-certificate",
)


def encoded(value):
    return base64.urlsafe_b64encode(value).decode().rstrip("=")


class RuntimeSignatureTests(unittest.TestCase):
    def setUp(self):
        self.key = ec.generate_private_key(ec.SECP256R1())
        self.der = self.key.public_key().public_bytes(
            serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo,
        )
        self.key_id = str(uuid4())
        self.runtime = uuid4()
        self.nonce = encoded(b"n"*32)
        self.body = b'{"fixture":true}'
        self.bearer = encoded(b"s"*32)
        self.verifier = RuntimeSignatureVerifier(ORIGIN)

    def packet(self, *, target=INSPECT, key_id=None, origin=ORIGIN, execution=True, **changes):
        key_id = self.key_id if key_id is None else key_id
        headers = {"Content-Type": "application/json", "Lighthouse-Runtime": str(self.runtime),
                   "Lighthouse-Machine-Certificate": "1"*64}
        if execution:
            headers["Authorization"] = "Bearer "+self.bearer
        msg = SimpleNamespace(method="POST", url=origin+target, headers=headers)
        now = datetime.now(UTC)
        params = dict(created=now, expires=now+timedelta(seconds=60), nonce=self.nonce,
                      label="runtime", tag=TAG, body=self.body, key_id=key_id,
                      covered_component_ids=COVERAGE + (("authorization",) if execution else ()))
        params.update(changes)
        resolver = MappingKeyResolver(public_keys={}, private_keys={key_id:self.key})
        HTTPMessageSigner(signature_algorithm=ALGORITHM, key_resolver=resolver).sign(msg, **params)
        return RuntimeWireRequest(target.encode(), self.body,
                                  tuple((k.lower().encode(), v.encode()) for k,v in msg.headers.items()))

    def verify(self, packet, *, key_id=None, secret=True, der=None):
        return self.verifier.verify(
            packet, key_id=self.key_id if key_id is None else key_id,
            public_spki=self.der if der is None else der, needs_execution_secret=secret,
        )

    def test_exact_profile_returns_native_proof_and_only_a_secret_verifier(self):
        packet = self.packet()
        result = self.verify(packet)
        self.assertEqual(result.runtime_uid,self.runtime)
        self.assertEqual(result.key_id,self.key_id)
        self.assertEqual(result.machine_fingerprint,"1"*64)
        self.assertEqual(result.execution_verifier,sha256(b"s"*32).digest())
        self.assertEqual(result.expires-result.created,60)
        self.assertNotIn(self.bearer,repr(packet))
        self.assertNotIn(self.nonce,repr(result))

    def test_candidate_uses_exact_public_spki_fingerprint(self):
        key_id = sha256(self.der).hexdigest()
        packet = self.packet(target=COMPLETE,key_id=key_id,execution=False)
        self.assertIsNone(self.verify(packet,key_id=key_id,secret=False).execution_verifier)
        with self.assertRaises(RuntimeProofError):
            self.verify(self.packet(key_id=key_id),key_id=key_id)

    def test_reject_noncanonical_origin(self):
        for invalid in ("http://host","https://Host","https://host:0443","https://host/",
                        "https://host:","https://u@host","https://host?","https://host#"):
            with self.subTest(value=invalid), self.assertRaises(RuntimeProofError):
                RuntimeSignatureVerifier(invalid)

    def test_reject_wrong_origin_time_nonce_and_coverage(self):
        now = datetime.now(UTC)
        for changes in (dict(origin="https://different.invalid"),dict(nonce="not-the-profile"),
                        dict(expires=now+timedelta(minutes=5)),dict(label="other"),
                        dict(include_alg=False),
                        dict(covered_component_ids=COVERAGE[:-1]+("authorization",))):
            with self.subTest(changes=changes),self.assertRaises(RuntimeProofError):
                self.verify(self.packet(**changes))

    def test_reject_changed_body_target_certificate_and_ambiguous_fields(self):
        valid = self.packet()
        for target, body, headers in (
            (valid.raw_target,b"{}",valid.headers),
            (b"/runtime/v1/sessions/inspect?x=1",valid.body,valid.headers),
            (valid.raw_target,valid.body,valid.headers+((b"Authorization",b"other"),)),
            (valid.raw_target,valid.body,valid.headers+((b"content-encoding",b"gzip"),)),
            (valid.raw_target,valid.body,valid.headers+((b"trailer",b"x"),)),
            (valid.raw_target,valid.body,tuple((k,v+b",other") if k==b"signature" else (k,v)
                                               for k,v in valid.headers)),
            (valid.raw_target,valid.body,tuple((k,b"2"*64) if k==b"lighthouse-machine-certificate" else (k,v)
                                               for k,v in valid.headers)),
        ):
            with self.assertRaises(RuntimeProofError):
                self.verify(RuntimeWireRequest(target,body,headers))
        with self.assertRaises(RuntimeProofError):
            self.verify(valid,der=self.der+b"extra")
