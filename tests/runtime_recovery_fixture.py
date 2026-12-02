"""Test-owned Runtime proof clients for the real disposable Owner recovery app."""

from base64 import b64encode, urlsafe_b64decode
from datetime import UTC, datetime
from hashlib import sha256
import json
from secrets import token_bytes
from types import SimpleNamespace
from uuid import uuid4

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from http_message_signatures import HTTPMessageSigner, MappingKeyResolver
from sqlalchemy import text

from src.backend.infrastructure.adapters.runtime_signatures import ALGORITHM, TAG
from tests.runtime_wire.exercise import CHALLENGE, ENROLL, RECOVER, SESSIONS, SLOT_FIELDS, token
from tests.runtime_wire.pki import issue, pem, subject

ORIGIN = "https://runtime.fixture.invalid:8443"


class OwnerWrites:
    """Use real HTTP grants and synthetic WebAuthn for each consequential mutation."""

    def __init__(self, test, client, authenticator, bearer, count):
        self.test, self.client, self.authenticator, self.count = test, client, authenticator, count
        self.headers = {"Authorization": "Bearer " + bearer, "Origin": "https://tauri.localhost"}
        bootstrap = client.get("/api/github/configuration", headers=self.headers)
        test.assert_status(bootstrap, 200)
        self.headers["X-Lighthouse-CSRF"] = bootstrap.json()["csrf_token"]

    def write(self, path, payload, expected=200):
        body = json.dumps(payload, separators=(",", ":")).encode()
        operation = str(uuid4())
        envelope = {
            "operation_uid": operation, "method": "POST", "path": path,
            "body_digest": token(sha256(body).digest()),
        }
        started = self.client.post("/api/owner/fresh/begin", headers=self.headers, json=envelope)
        self.test.assert_status(started, 200)
        self.authenticator.challenge = urlsafe_b64decode(started.json()["options"]["challenge"] + "=")
        self.count += 1
        finished = self.client.post("/api/owner/fresh/finish", headers=self.headers, json=envelope | {
            "credential_id": token(self.authenticator.id),
            "credential": json.loads(self.authenticator.assertion(count=self.count)),
        })
        self.test.assert_status(finished, 200)
        result = self.client.post(path, content=body, headers=self.headers | {
            "Content-Type": "application/json", "X-Lighthouse-Operation": operation,
        })
        self.test.assert_status(result, expected)
        return result.json()


class RuntimeCredential:
    """Keep one leaf, signer and original Session intent entirely in memory."""

    def __init__(self, test, ca, target, installation, epoch, *, not_before=None):
        self.test, self.target = test, target
        ca_key, ca_cert = ca
        machine_key = ec.generate_private_key(ec.SECP256R1())
        leaf = issue("disposable recovery leaf", machine_key.public_key(), ca_cert.subject, ca_key,
                     client=True, not_before=not_before)
        self.certificate = pem(leaf).decode("ascii")
        self.fingerprint = leaf.fingerprint(hashes.SHA256()).hex()
        self.private = ec.generate_private_key(ec.SECP256R1())
        self.spki = self.private.public_key().public_bytes(
            serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo,
        )
        self.key_digest = sha256(self.spki).hexdigest()
        self.context = {"authority_epoch": epoch,
                        "audience": f"urn:lighthouse:installation:{installation}:runtime:v1"}
        self.operation, self.secret = str(uuid4()), token_bytes(32)

    def send(self, client, route, payload, signed=None):
        """Exercise the actual Runtime ASGI app after the proxy TLS boundary."""
        headers = {"Lighthouse-Machine-Certificate": self.fingerprint, "Content-Type": "application/json"}
        if signed is not None:
            body, proof_headers = signed
            return client.post(route, headers=headers | proof_headers, content=body)
        return client.post(route, headers=headers, json=payload)

    def sign(self, route, payload, challenge, key_id, secret=None):
        """Sign the original route and request with the generated test key."""
        body = json.dumps(payload | {"challenge_uid": challenge["challenge_uid"]},
                          separators=(",", ":")).encode()
        message = SimpleNamespace(method="POST", url=ORIGIN + route, headers={
            "Content-Type": "application/json", "Lighthouse-Runtime": self.target["runtime_uid"],
            "Lighthouse-Machine-Certificate": self.fingerprint,
        })
        covered = ("@method", "@authority", "@target-uri", "content-type", "content-digest",
                   "lighthouse-runtime", "lighthouse-machine-certificate")
        if secret is not None:
            message.headers["Authorization"] = "Bearer " + token(secret)
            covered += ("authorization",)
        signer = HTTPMessageSigner(signature_algorithm=ALGORITHM,
                                   key_resolver=MappingKeyResolver(private_keys={key_id: self.private}, public_keys={}))
        signer.sign(message, key_id=key_id, body=body, label="runtime", tag=TAG,
                    nonce=challenge["nonce"], covered_component_ids=covered,
                    created=datetime.fromtimestamp(challenge["issued_at"], UTC),
                    expires=datetime.fromtimestamp(challenge["expires_at"], UTC))
        return body, message.headers

    def register(self, owner, client):
        machine = self.target["machine_uid"]
        result = owner.write(f"/api/machines/{machine}/certificates", {"certificate_chain": self.certificate})
        self.target["machine_certificate_uid"] = result["uid"]
        probe = self.send(client, CHALLENGE, self.certificate_probe)
        self.test.assert_status(probe, 200)
        self.test.assertEqual(probe.json()["fingerprint"], self.fingerprint)
        owner.write(f"/api/machine-certificates/{result['uid']}/activate", {})

    @property
    def certificate_probe(self):
        return {"purpose": "certificate_probe", "machine_certificate_uid": self.target["machine_certificate_uid"]}

    def authorize(self, owner):
        permit = owner.write(f"/api/runtimes/{self.target['runtime_uid']}/enrollment-authorizations", self.target)
        return self.context | self.target | {
            "operation_uid": str(uuid4()), "authorization_uid": permit["uid"],
            "credential": permit["credential"], "public_spki": b64encode(self.spki).decode(),
        }

    def enroll(self, owner, client, *, permit=None):
        if permit is None:
            permit = self.authorize(owner)
        self.test.assert_status(self.send(client, ENROLL, permit), 200)
        self.complete_enrollment(client, permit)
        return permit

    def complete_enrollment(self, client, permit):
        """Prove the enrolled candidate with the private key matching its SPKI."""
        intent = self.context | self.target | {
            "purpose": "enrollment_complete", "operation_uid": permit["operation_uid"],
            "fingerprint": self.key_digest,
        }
        response = self.send(client, CHALLENGE, intent)
        self.test.assert_status(response, 200)
        route = ENROLL + "/complete"
        finished = self.send(client, route, None, self.sign(route, intent, response.json(), self.key_digest))
        self.test.assert_status(finished, 200)
        self.test.assertEqual(finished.json()["state"], "active")
        self.binding = self.context | self.target | {"authentication_key_uid": finished.json()["authentication_key_uid"]}

    def challenge_intent(self, purpose, *, operation=None):
        return self.binding | {"operation_uid": operation or self.operation, "purpose": purpose,
                               "execution_verifier": token(sha256(self.secret).digest())}

    def open_session(self, client):
        query = self.challenge_intent("session_create")
        started = self.send(client, CHALLENGE, query)
        self.test.assert_status(started, 200)
        change = self.binding | {"operation_uid": self.operation, "purpose": "session_create", "mode": "create",
                                 "proposal": {field: started.json()[field] for field in SLOT_FIELDS}}
        response = self.send(client, SESSIONS, None, self.sign(
            SESSIONS, change, started.json(), self.binding["authentication_key_uid"], self.secret))
        self.test.assert_status(response, 200)
        self.test.assertTrue(response.json()["current"])
        self.session = response.json()["session"]
        returned, signed = self.prepare_recovery(client)
        verified = self.send(client, RECOVER, None, signed)
        self.test.assert_status(verified, 200)
        self.test.assertEqual(verified.json()["session"], self.session)
        # Preserve a second, still-unused signed request for restore/restart checks.
        self.recovery_intent, self.recovery_wire = self.prepare_recovery(client)
        self.test.assertEqual(returned, self.recovery_intent)

    def prepare_recovery(self, client):
        intent = self.challenge_intent("operation_recovery")
        begun = self.send(client, CHALLENGE, intent)
        self.test.assert_status(begun, 200)
        recovered = begun.json()
        payload = self.binding | {"operation_uid": self.operation, "purpose": "operation_recovery",
                                  "session_uid": recovered["result_session_uid"],
                                  "session_fence": recovered["result_fence"]}
        return intent, self.sign(RECOVER, payload, recovered, self.binding["authentication_key_uid"], self.secret)

    def assert_denied(self, client, code, *, epoch=None):
        intent = self.challenge_intent("session_create", operation=str(uuid4()))
        recovery = self.recovery_intent
        if epoch is not None:
            intent |= {"authority_epoch": epoch}
            recovery = recovery | {"authority_epoch": epoch}
        for path, payload, wire in (
            (CHALLENGE, intent, None),
            (CHALLENGE, recovery, None),
            (RECOVER, None, self.recovery_wire),
            (CHALLENGE, self.certificate_probe, None),
        ):
            with self.test.subTest(path=path, purpose=payload and payload.get("purpose"), code=code):
                reply = self.send(client, path, payload, wire)
                self.test.assert_status(reply, code)
                self.test.assertEqual(reply.json(), {
                    "code": "runtime_recovery_required" if code == 503 else "runtime_proof_rejected",
                })


def disposable_ca():
    key = ec.generate_private_key(ec.SECP256R1())
    return key, issue("disposable recovery CA", key.public_key(), subject("disposable recovery CA"), key, ca=True)


def authority_snapshot(db):
    """Compare all durable authority and history, excluding best-effort denial audit."""
    tables = (
        "installation_security", "agents", "machines", "agent_runtimes", "runtime_machine_associations",
        "machine_certificates", "runtime_authentication_keys", "enrollment_authorizations",
        "runtime_sessions", "runtime_authentication_operations", "runtime_authentication_challenges",
        "runtime_key_transitions", "runtime_credential_retirements", "runtime_recovery_receipts",
    )
    with db.engine.begin() as connection:
        connection.exec_driver_sql("SET TRANSACTION READ ONLY")
        state = tuple(connection.execute(text(
            f"SELECT to_jsonb(r)::text FROM {table} AS r ORDER BY r.uid")).scalars().all() for table in tables)
        return sha256(json.dumps(state, separators=(",", ":")).encode()).hexdigest()
