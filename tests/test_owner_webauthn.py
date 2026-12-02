"""Verify the pinned profile against an ephemeral, test-owned WebAuthn key."""

import base64
import hashlib
import json
import unittest
from uuid import uuid4

import cbor2
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec

from src.backend.domain.errors.owner_security import OwnerAuthorizationError
from src.backend.infrastructure.adapters.owner_webauthn import OwnerWebAuthn


def _encoded(raw):
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


class OwnerWebAuthnTests(unittest.TestCase):
    def setUp(self):
        self.verifier = OwnerWebAuthn()
        self.uid = uuid4()
        self.challenge = bytes(range(32))
        self.rp_hash = hashlib.sha256(b"tauri.localhost").digest()
        self.id = uuid4().bytes
        self.key = ec.generate_private_key(ec.SECP256R1())
        public = self.key.public_key().public_numbers()
        self.cose = cbor2.dumps({
            1: 2, 3: -7, -1: 1, -2: public.x.to_bytes(32, "big"), -3: public.y.to_bytes(32, "big"),
        })

    def client(self, kind, *, origin="https://tauri.localhost", challenge=None, cross=False):
        return json.dumps({
            "type": kind, "origin": origin, "crossOrigin": cross,
            "challenge": _encoded(self.challenge if challenge is None else challenge),
        }, separators=(",", ":")).encode()

    def envelope(self, **response):
        value = _encoded(self.id)
        return json.dumps({"id": value, "rawId": value, "type": "public-key",
                           "response": response}).encode()

    def registration_response(self):
        raw = (self.rp_hash + bytes([0x45]) + bytes(4) + bytes(16)
               + len(self.id).to_bytes(2, "big") + self.id + self.cose)
        return self.envelope(
            clientDataJSON=_encoded(self.client("webauthn.create")),
            attestationObject=_encoded(cbor2.dumps({"fmt": "none", "attStmt": {}, "authData": raw})),
        )

    def register(self):
        return self.verifier.verify_registration(self.registration_response(), self.challenge)

    def assertion(self, *, flags=0x05, origin="https://tauri.localhost", count=1,
                  challenge=None, handle=None, valid_key=True, rp_hash=None, cross=False):
        client = self.client("webauthn.get", origin=origin, challenge=challenge, cross=cross)
        auth = (self.rp_hash if rp_hash is None else rp_hash) + bytes([flags]) + count.to_bytes(4, "big")
        key = self.key if valid_key else ec.generate_private_key(ec.SECP256R1())
        signature = key.sign(auth + hashlib.sha256(client).digest(), ec.ECDSA(hashes.SHA256()))
        return self.envelope(clientDataJSON=_encoded(client), authenticatorData=_encoded(auth),
                             signature=_encoded(signature), userHandle=handle)

    def test_registration_options_are_fixed_and_verification_required(self):
        options = json.loads(self.verifier.registration_options(self.uid, self.challenge))
        self.assertEqual(options["rp"]["id"], "tauri.localhost")
        self.assertEqual(options["attestation"], "none")
        self.assertEqual(options["authenticatorSelection"]["authenticatorAttachment"], "platform")
        self.assertEqual(options["authenticatorSelection"]["userVerification"], "required")
        self.assertEqual([p["alg"] for p in options["pubKeyCredParams"]], [-7])
        assertion = json.loads(self.verifier.assertion_options((self.id,), self.challenge))
        self.assertEqual(assertion["allowCredentials"][0]["id"], _encoded(self.id))

    def test_valid_registration_and_signed_assertion(self):
        credential = self.register()
        self.assertEqual((credential.credential_id, credential.sign_count), (self.id, 0))
        self.assertEqual(self.verifier.verify_assertion(
            self.assertion(handle=_encoded(self.uid.bytes)), self.challenge, credential, self.uid,
        ), 1)

    def test_negative_profile_checks_are_sanitized(self):
        credential = self.register()
        for changes in (
            {"flags": 0x01}, {"flags": 0x04}, {"flags": 0x0D},
            {"flags": 0x1D},
            {"origin": "http://tauri.localhost"}, {"challenge": b"x" * 32},
            {"handle": _encoded(uuid4().bytes)}, {"valid_key": False},
            {"rp_hash": b"x" * 32}, {"cross": True},
        ):
            with self.subTest(changes=changes), self.assertRaisesRegex(
                OwnerAuthorizationError, "^Valid Owner authorization is required",
            ):
                self.verifier.verify_assertion(self.assertion(**changes),
                                               self.challenge, credential, self.uid)
        from dataclasses import replace
        with self.assertRaises(OwnerAuthorizationError):
            self.verifier.verify_assertion(self.assertion(), self.challenge,
                                           replace(credential, sign_count=1), self.uid)
