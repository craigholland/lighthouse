"""Bounded ephemeral signing and Linux verified TLS for the disposable fixture."""

from base64 import b64decode, b64encode
from datetime import UTC, datetime
from http.client import HTTPSConnection, HTTPException
import json
import os
import socket
import ssl
import sys
from types import SimpleNamespace

from cryptography.hazmat.primitives import serialization
from http_message_signatures import HTTPMessageSigner, MappingKeyResolver, algorithms

from pki import HOST, ROOT

PORT = int(os.environ["FIXTURE_PORT"])
ORIGIN = f"https://{HOST}:{PORT}"
PATHS = {
    "/runtime/v1/challenges", "/runtime/v1/enrollments", "/runtime/v1/enrollments/complete",
    "/runtime/v1/sessions", "/runtime/v1/sessions/inspect", "/runtime/v1/operations/recover",
}
FIELDS = (
    "@method", "@authority", "@target-uri", "content-type", "content-digest",
    "lighthouse-runtime", "lighthouse-machine-certificate",
)
ALGORITHM = algorithms.ECDSA_P256_SHA256


class FixtureTLS(HTTPSConnection):
    """Keep the configured authority and verify the TLS name across a fixed fixture dial."""

    def connect(self):
        """Dial only the isolated Caddy ingress alias, never the backend."""
        raw = socket.create_connection(("fixture-edge", 8443), timeout=self.timeout)
        try:
            self.sock = self._context.wrap_socket(raw, server_hostname=self.host)
        except BaseException:
            raw.close()
            raise


def send_linux(command):
    """Send bounded immutable bytes with the fixture-only Machine TLS key."""
    if command["target"] not in PATHS and command["target"] != "/health/ready":
        raise ValueError("Unexpected test target")
    trust = ssl.create_default_context(cafile=str(ROOT / "edge/ca.pem"))
    trust.load_cert_chain(ROOT / "edge/admitted/linux.pem", ROOT / "linux-machine.key")
    headers = {**command["headers"], "Lighthouse-Machine-Certificate": "0" * 64,
               "X-Forwarded-Host": "ignored.invalid", "Origin": "https://ignored.invalid"}
    if command["post"]:
        headers["Content-Type"] = "application/json"
    client = FixtureTLS(HOST, PORT, context=trust, timeout=7)
    try:
        client.request("POST" if command["post"] else "GET", command["target"],
                       body=b64decode(command["body"]) if command["post"] else None, headers=headers)
        response = client.getresponse()
        raw = response.read(32769)
        if response.length not in (None, 0) or 200 <= response.status < 300 and not raw:
            return {"transport": "IncompleteResponse"}
        if len(raw) > 32768:
            raise ValueError("Fixture response exceeded bound")
        return {"status": response.status, "version": str(response.version), "body": raw.decode()}
    except (HTTPException, OSError) as error:
        return {"transport": type(error).__name__}
    finally:
        client.close()


def message(command):
    """Prepare through the pinned RFC 9421 library and keep body bytes immutable."""
    assert command["target"] in PATHS
    challenge = command["challenge"]
    headers = {
        "Content-Type": "application/json", "Lighthouse-Runtime": command["runtime"],
        "Lighthouse-Machine-Certificate": command["fingerprint"],
    }
    fields = FIELDS
    if command.get("secret"):
        headers["Authorization"] = "Bearer " + command["secret"]
        fields += ("authorization",)
    msg = SimpleNamespace(method="POST", url=ORIGIN + command["target"], headers=headers)
    signer = HTTPMessageSigner(signature_algorithm=ALGORITHM)
    prepared = signer.prepare(
        msg, key_id=command["keyid"], body=b64decode(command["body"]), label="runtime",
        tag="lighthouse-runtime-v1", nonce=challenge["nonce"],
        created=datetime.fromtimestamp(challenge["issued_at"], UTC),
        expires=datetime.fromtimestamp(challenge["expires_at"], UTC),
        covered_component_ids=fields,
    )
    return signer, msg, prepared


def apply(preparation, signature):
    """Emit only header fields that the selected TLS bridge actually sends."""
    signer, msg, prepared = preparation
    signer.apply(msg, prepared, signature)
    return {"headers": {key: value for key, value in msg.headers.items()
                        if key.lower() not in ("content-type", "lighthouse-machine-certificate")}}


def serve():
    """Handle one line at a time; never log decoded requests, secrets or key bytes."""
    private = serialization.load_pem_private_key((ROOT / "linux-signing.key").read_bytes(), password=None)
    saved = None
    print(json.dumps({"ready": True}), flush=True)
    for line in sys.stdin:
        try:
            assert len(line) <= 65536
            command = json.loads(line)
            action = command["action"]
            if action == "send":
                response = send_linux(command)
            elif action == "prepare":
                saved = message(command)
                response = {"base": b64encode(saved[2].signature_base).decode()}
            elif action == "apply":
                assert saved is not None
                response = apply(saved, b64decode(command["signature"], validate=True))
                saved = None
            elif action == "software-sign":
                value = message(command)
                resolver = MappingKeyResolver(private_keys={command["keyid"]: private}, public_keys={})
                signature = ALGORITHM(private_key=resolver.resolve_private_key(command["keyid"])).sign(value[2].signature_base)
                response = apply(value, signature)
            else:
                raise ValueError("Unexpected fixture action")
        except Exception as failure:
            response = {"failed": type(failure).__name__}
            saved = None
        print(json.dumps(response), flush=True)


if __name__ == "__main__":
    serve()
