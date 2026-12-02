"""Exercise the same exact signed Runtime intent on Windows and Linux fixtures."""

from base64 import b64encode
from datetime import datetime
from hashlib import sha256
import json
from secrets import token_bytes
from uuid import uuid4

CHALLENGE = "/runtime/v1/challenges"
SESSIONS = "/runtime/v1/sessions"
RECOVER = "/runtime/v1/operations/recover"
INSPECT = "/runtime/v1/sessions/inspect"
ENROLL = "/runtime/v1/enrollments"
SLOT_FIELDS = (
    "expected_session_uid", "expected_session_lease_expires_at", "expected_fence",
    "proposed_session_uid", "proposed_fence",
)


def encode(data):
    """Keep the exact bytes stable for signature digest and TLS transmission."""
    return b64encode(json.dumps(data, separators=(",", ":"), allow_nan=False).encode()).decode()


def token(data):
    """Encode an execution secret or public verifier in its single wire form."""
    from base64 import urlsafe_b64encode
    return urlsafe_b64encode(data).decode().rstrip("=")


class Client:
    """Associate one fixture's fixed platform signer and TLS transport."""

    def __init__(self, platform, bridge, tools, target, spki, admin):
        self.platform, self.bridge, self.tools, self.admin = platform, bridge, tools, admin
        self.target = {k: target[k] for k in (
            "runtime_uid", "machine_uid", "machine_certificate_uid", "association_uid",
        )}
        self.binding = {**self.target, "authority_epoch": target["authority_epoch"], "audience": target["audience"]}
        self.fingerprint = target["fingerprint"]
        self.spki = spki

    def send(self, path, body=None, *, wire=None, headers=None, version=1, certificate="machine"):
        """Send only through the selected Caddy fixture, preserving signed bytes."""
        wire = wire if wire is not None else (encode(body) if body is not None else "")
        return self.bridge(
            action="send", target=path, body=wire, post=bool(wire), headers=headers or {},
            version=version, certificate=certificate,
        )

    def get(self, response, expected=200):
        """Require an exact status and never echo a fixture response in diagnostics."""
        if response.get("status") != expected:
            safe = {k: v for k, v in response.items() if k in ("status", "transport", "failed")}
            raise AssertionError(f"{self.platform} expected {expected}, got {safe}")
        return json.loads(response["body"])

    def sign(self, path, body, challenge, keyid, secret=None):
        """Prepare the standard envelope, then call the selected signing key only."""
        wire = encode(body)
        args = dict(target=path, body=wire, challenge=challenge, keyid=keyid,
                    runtime=self.target["runtime_uid"], fingerprint=self.fingerprint,
                    secret=None if secret is None else token(secret))
        if self.platform == "windows":
            staged = self.tools(action="prepare", **args)
            signature = self.bridge(action="sign", base=staged["base"])
            headers = self.tools(action="apply", signature=signature["signature"])["headers"]
        else:
            headers = self.tools(action="software-sign", **args)["headers"]
        return wire, headers

    def challenge(self, intent, *, expected=200):
        """Validate the returned purpose, audience, correlation IDs and proof clock."""
        response = self.send(CHALLENGE, intent)
        if expected != 200:
            return self.get(response, expected)
        challenge = self.get(response)
        for key in ("purpose", "operation_uid", "runtime_uid", "machine_certificate_uid", "association_uid", "audience"):
            assert challenge[key] == intent[key], key
        assert 0 < challenge["expires_at"] - challenge["issued_at"] <= 60
        return challenge

    def enroll(self):
        """Prove observed Machine mTLS and complete enrollment with the original key."""
        state = self.get(self.send(CHALLENGE, {
            "purpose": "certificate_probe", "machine_certificate_uid": self.target["machine_certificate_uid"],
        }))
        assert state["state"] == "registered" and state["observed_at"] and state["fingerprint"] == self.fingerprint
        permit = self.admin("authorize", self.target)
        fingerprint = sha256(self.spki).hexdigest()
        operation = str(uuid4())
        result = self.get(self.send(ENROLL, {
            **self.binding, "operation_uid": operation, "authorization_uid": permit["uid"],
            "credential": permit["credential"], "public_spki": b64encode(self.spki).decode(),
        }))
        assert result["state"] == "candidate" and result["fingerprint"] == fingerprint
        intent = {**self.binding, "purpose": "enrollment_complete", "operation_uid": operation,
                  "fingerprint": fingerprint}
        challenge = self.challenge(intent)
        path = ENROLL + "/complete"
        body, headers = self.sign(path, {**intent, "challenge_uid": challenge["challenge_uid"]}, challenge, fingerprint)
        result = self.get(self.send(path, wire=body, headers=headers, version=2 if self.platform == "windows" else 1))
        assert result["operation_uid"] == operation and result["state"] == "active" and result["outcome"] == "committed"
        self.binding["authentication_key_uid"] = result["authentication_key_uid"]
        print(f"{self.platform}: real enrollment committed; Machine witness {self.fingerprint}", flush=True)

    def session_challenge(self, params, purpose, secret, uid=None, expected=200):
        """Keep the existing attempt UUID and accept precisely its server observation."""
        intent = {**self.binding, "operation_uid": params, "purpose": purpose,
                  "execution_verifier": token(sha256(secret).digest())}
        if uid is not None:
            intent["session_uid"] = uid
        challenge = self.challenge(intent, expected=expected)
        if expected == 200:
            assert challenge["authentication_key_uid"] == self.binding["authentication_key_uid"]
        return challenge

    def submit_session(self, challenge, secret, mode=None, *, version=1):
        """Sign exact server fields, with no implicit retries or altered attempts."""
        purpose = challenge["purpose"]
        path = {"operation_recovery": RECOVER, "session_inspect": INSPECT}.get(purpose, SESSIONS)
        data = {**self.binding, "operation_uid": challenge["operation_uid"], "purpose": purpose,
                "challenge_uid": challenge["challenge_uid"]}
        if mode is not None:
            proposal = {key: challenge[key] for key in SLOT_FIELDS}
            assert proposal["proposed_session_uid"]
            old, new = proposal["expected_fence"], proposal["proposed_fence"]
            assert old["authority_epoch"] == new["authority_epoch"] == self.binding["authority_epoch"]
            assert new["counter"] == old["counter"] + 1
            data |= {"mode": mode, "proposal": proposal}
        else:
            assert challenge["proposed_session_uid"] is None
            data |= {"session_uid": challenge["result_session_uid"], "session_fence": challenge["result_fence"]}
        body, headers = self.sign(path, data, challenge, self.binding["authentication_key_uid"], secret)
        return self.send(path, wire=body, headers=headers, version=version)

    def recover(self, operation, secret, original, *, current, version=1):
        """Obtain a fresh proof and reconcile only the exact original descriptor."""
        chase = self.session_challenge(operation, "operation_recovery", secret)
        assert chase["result_session_uid"] == original["uid"]
        receipt = self.get(self.submit_session(chase, secret, version=version))
        result = receipt["session"]
        assert receipt["current"] is current and receipt["outcome"] == original["outcome"]
        assert result["uid"] == original["uid"] and result["fence"]["counter"] == original["counter"]
        assert datetime.fromisoformat(result["lease_expires_at"]) == datetime.fromisoformat(original["lease_expires_at"])
        return result

    def lose(self, challenge, secret, mode, *, version=1):
        """Correlate a withheld response with the immutable result committed to PostgreSQL."""
        response = self.submit_session(challenge, secret, mode, version=version)
        assert "transport" in response or response.get("status") == 502, (
            self.platform, mode, {k: v for k, v in response.items() if k != "body"}
        )
        measured = self.admin("observe", {"operation": challenge["operation_uid"]})
        assert measured["uid"] == challenge["proposed_session_uid"]
        assert measured["counter"] == challenge["proposed_fence"]["counter"]
        return measured

    def run(self):
        """Verify enrollment, replacement, read-only inspection and both recovery paths."""
        self.get(self.send("/health/ready"))
        if self.platform == "windows":
            for certificate in ("missing", "wrong"):
                rejected = self.send("/health/ready", certificate=certificate)
                assert rejected.get("transport") == "SecureConnectionError"
            self._edge_negatives()
        self.enroll()
        version = 2 if self.platform == "windows" else 1
        operation, secret = str(uuid4()), token_bytes(32)
        initial = self.session_challenge(operation, "session_create", secret)
        assert initial["expected_session_uid"] is None
        first = self.lose(initial, secret, "create", version=version)
        recover = self.session_challenge(operation, "operation_recovery", secret)
        assert self.submit_session(recover, token_bytes(32)).get("status") == 401
        live = self.recover(operation, secret, first, current=True, version=version)
        inspection = self.session_challenge(operation, "session_inspect", secret, live["uid"])
        reply = self.get(self.submit_session(inspection, secret, version=version))
        assert reply["current"] and reply["session"] == live

        fresh_operation, fresh_secret = str(uuid4()), token_bytes(32)
        replacement = self.session_challenge(
            fresh_operation, "session_replacement_proposal", fresh_secret, live["uid"],
        )
        proposal = self.get(self.submit_session(replacement, fresh_secret, "prepare-replacement"), 202)
        assert proposal["proposal_operation_uid"] == fresh_operation and not proposal["current"]
        denied = self.session_challenge(fresh_operation, "session_replace", fresh_secret, live["uid"], expected=401)
        assert denied["code"] == "runtime_proof_rejected"
        assert self.admin("approve", {"operation": fresh_operation, "proposal": proposal["proposal"]})["approved"]
        activate = self.session_challenge(fresh_operation, "session_replace", fresh_secret, live["uid"])
        second = self.lose(activate, fresh_secret, "replace")
        assert second["counter"] == first["counter"] + 1
        replacement_result = self.recover(fresh_operation, fresh_secret, second, current=True, version=version)
        assert replacement_result["uid"] != live["uid"]
        self.recover(operation, secret, first, current=False)
        self.session_challenge(operation, "session_inspect", secret, live["uid"], expected=401)
        print(f"{self.platform}: create and replacement replies withheld after commit; "
              "original UUID, fence and expiry recovered; inspection did not renew", flush=True)
        return replacement_result, fresh_secret

    def _edge_negatives(self):
        """Verify Caddy, not backend default routing, rejects these edge requests."""
        for path in ("/api/agents", "/health/ready?fixture=1", "/health//ready", "/health/READY"):
            response = self.send(path, version=1)
            assert response.get("status") == 404 and response["body"] == "Not found.", path
        body = {"purpose": "certificate_probe", "machine_certificate_uid": self.target["machine_certificate_uid"]}
        for version in (1, 2):
            for label, field in (
                ("Content-Encoding", "gzip"), ("TE", "trailers"), ("Signature", ["one", "two"]),
            ):
                response = self.send(CHALLENGE, body, headers={label: field}, version=version)
                assert response.get("status") in (400, 422), (label, version, response.get("status"))
