"""Exercise the independent Node in a uniquely named disposable Compose project."""

import argparse
from base64 import b64decode, b64encode
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
import json
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
from uuid import uuid4

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, ed25519
from cryptography.x509.oid import NameOID
from lighthouse.node.administration.v1 import administration_pb2 as admin
from lighthouse.node.runtime.v1 import runtime_pb2 as runtime


ROOT = Path(__file__).resolve().parents[1]


def _port():
    """Allocate a candidate loopback port; Compose must still acquire it explicitly."""
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        return listener.getsockname()[1]


def _certificate(directory):
    """Generate a short-lived synthetic Node TLS identity without external PKI."""
    key = ec.generate_private_key(ec.SECP256R1())
    subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "localhost")])
    now = datetime.now(UTC)
    from ipaddress import ip_address
    cert = (
        x509.CertificateBuilder().subject_name(subject).issuer_name(subject)
        .public_key(key.public_key()).serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(minutes=2)).not_valid_after(now + timedelta(minutes=15))
        .add_extension(x509.SubjectAlternativeName([
            x509.DNSName("localhost"), x509.DNSName("node"), x509.IPAddress(ip_address("127.0.0.1")),
        ]), critical=False).sign(key, hashes.SHA256())
    )
    (directory / "node-key").write_bytes(key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption(),
    ))
    (directory / "node-cert").write_bytes(cert.public_bytes(serialization.Encoding.PEM))


class Fixture:
    """Own and verify teardown for one Compose project, never the normal stack."""

    def __init__(self, directory, args):
        """Build process-local synthetic Docker environment and endpoint metadata."""
        self.directory = directory
        self.project = "lighthouse-dot-03b-" + uuid4().hex[:12]
        self.grpc_port, self.http_port, self.backend_port = _port(), _port(), _port()
        if len({self.grpc_port, self.http_port, self.backend_port}) != 3:
            raise RuntimeError("Disposable port candidates overlapped")
        # Prevent arbitrary inherited Compose/deployment values selecting retained
        # volumes or private configuration before the fixture even starts.
        self.environment = {key: value for key, value in os.environ.items() if not (
            key.upper().startswith(("LIGHTHOUSE_", "COMPOSE_")) or
            key.upper() in {"DOCKER_HOST", "DOCKER_CONTEXT", "DOCKER_TLS_VERIFY", "DOCKER_CERT_PATH", "WSLENV"}
        )}
        self.docker = ["docker", "--context", "default"]
        if args.wsl:
            self.docker = ["wsl.exe", "-d", args.wsl, "--cd", str(ROOT), "--exec", "docker", "--context", "default"]
        self._prefix = (["wsl.exe", "-d", args.wsl, "--exec", "wslpath", "-a"] if args.wsl else None)
        self._translated_directory = (str(directory) if self._prefix is None else
            subprocess.check_output([*self._prefix, directory.as_posix()], timeout=30, text=True).strip())
        _certificate(directory)
        self.service_token = secrets.token_hex(32)
        for name in ("admin", "migrate", "backend", "node", "redis"):
            (directory / name).write_text(secrets.token_hex(32), encoding="ascii")
        (directory / "token").write_text(self.service_token, encoding="ascii")
        # Other stack services remain stopped; required interpolation gets unused inert file paths.
        names = {
            "DB_ADMIN_PASSWORD_FILE": "admin", "DB_MIGRATE_PASSWORD_FILE": "migrate",
            "DB_BACKEND_PASSWORD_FILE": "backend", "DB_NODE_PASSWORD_FILE": "node",
            "REDIS_PASSWORD_FILE": "redis", "NODE_CERTIFICATE_FILE": "node-cert",
            "NODE_PRIVATE_KEY_FILE": "node-key", "NODE_CA_FILE": "node-cert",
            "NODE_SERVICE_TOKEN_FILE": "token", "OPENBAO_CA_FILE": "node-cert",
            "OPENBAO_CERTIFICATE_FILE": "node-cert", "OPENBAO_PRIVATE_KEY_FILE": "node-key",
            "OPENBAO_ROLE_ID_FILE": "unused", "OPENBAO_SECRET_ID_FILE": "unused",
            "LAN_CERTIFICATE_FILE": "node-cert", "LAN_PRIVATE_KEY_FILE": "node-key",
            "CLIENT_CA_FILE": "node-cert",
        }
        (directory / "unused").touch()
        (directory / "allowed").mkdir()
        environment = {f"LIGHTHOUSE_{key}": self.linux_path(directory / name) for key, name in names.items()}
        environment.update(
            LIGHTHOUSE_ALLOWED_CLIENTS_DIRECTORY=self.linux_path(directory / "allowed"),
            LIGHTHOUSE_COMPOSE_PROJECT=self.project,
            LIGHTHOUSE_IMAGE=args.image, LIGHTHOUSE_POSTGRES_IMAGE=args.postgres_image,
            LIGHTHOUSE_OPENBAO_IMAGE="unused", LIGHTHOUSE_CADDY_IMAGE="unused",
            LIGHTHOUSE_LAN_HOST="lighthouse.example.test", LIGHTHOUSE_LAN_BIND_ADDRESS="192.0.2.2",
            LIGHTHOUSE_NODE_GRPC_HOST_PORT=str(self.grpc_port), LIGHTHOUSE_NODE_HTTP_HOST_PORT=str(self.http_port),
        )
        env_path = directory / "fixture.env"
        env_path.write_text("".join(f"{key}='{value}'\n" for key, value in environment.items()), encoding="ascii")
        ports_path = directory / "backend-port.yaml"
        ports_path.write_text(
            "services:\n  backend:\n    ports: !override\n"
            f"      - '127.0.0.1:{self.backend_port}:8000'\n", encoding="ascii",
        )
        self.compose_command = [
            *self.docker, "compose", "-p", self.project, "--env-file", self.linux_path(env_path),
            "-f", "compose.yaml", "-f", "compose.node.yaml", "-f", self.linux_path(ports_path),
        ]

    def linux_path(self, path):
        """Translate only a generated disposable path for WSL Docker."""
        if path.parent != self.directory:
            raise ValueError("Expected a disposable fixture child")
        return self._translated_directory + "/" + path.name

    def compose(self, *args, input=None):
        """Run one bounded command restricted to this generated project."""
        return subprocess.run([*self.compose_command, *args], cwd=ROOT, input=input, env=self.environment,
                              capture_output=True, check=True, timeout=90, text=True).stdout.strip()

    def sql(self, role, script):
        """Execute only synthetic fixture SQL through one of the actual database roles."""
        return self.compose("exec", "-T", "db", "psql", "--no-psqlrc", "-U", role, "-d", "lighthousedb",
                            "-v", "ON_ERROR_STOP=1", "-Atq", input=script)

    def redis(self, *args):
        """Query disposable Redis without printing the private fixture password."""
        return self.compose("exec", "-T", "redis", "sh", "-ec",
                            'REDISCLI_AUTH="$(cat /run/secrets/redis_password)" exec redis-cli "$@"', "redis-cli", *args)

    def backend_possession(self, runtime_uid):
        """Exercise the actual Backend summary with its own configured TLS/token."""
        return self.compose("exec", "-T", "backend", "python", "-c", """
import os
import sys
from uuid import UUID
from src.backend.infrastructure.adapters.node_proof import node_proof_reader
from src.backend.infrastructure.configuration import RuntimeSettings
from src.backend.infrastructure.database.sqlalchemy.session import Database
from src.backend.services.api.native_grpc import _NativeServices
database = Database(RuntimeSettings.from_environment().database_url)
try:
    with node_proof_reader(os.environ) as proof, database.open() as scope:
        app = _NativeServices(database, b'', proof)
        print(app.credentials(scope).summary(UUID(sys.argv[1])).possession.value)
finally:
    database.dispose()
""", str(runtime_uid))


    def check_topology(self):
        """Prove disposable networks/volumes and render, but never apply, the proposal."""
        resolved = json.loads(self.compose("config", "--format", "json"))
        assert resolved["name"] == self.project
        for component in ("networks", "volumes"):
            assert all(value["name"].startswith(self.project + "_") and not value.get("external")
                       for value in resolved[component].values()), f"Non-disposable Compose {component}"
        original = set(resolved["services"]["node"]["networks"])
        assert original == {"database", "node_rpc", "node_state"}
        proposal = subprocess.check_output(
            [*self.compose_command, "-f", "compose.node-ingress.proposed.yaml", "config", "--format", "json"],
            cwd=ROOT, env=self.environment, text=True, timeout=20,
        )
        proposed = json.loads(proposal)
        assert set(proposed["services"]["node"]["networks"]) == original | {"node_ingress"}
        assert proposed["services"]["node"]["ports"] == resolved["services"]["node"]["ports"]
        assert {port["host_ip"] for port in proposed["services"]["node"]["ports"]} == {"127.0.0.1"}
        for service in ("backend", "redis", "caddy", "db", "openbao"):
            assert resolved["services"][service] == proposed["services"][service]
        print("Proposal renders as Node-only loopback ingress; proposal was not started", flush=True)

    def probe(self, action, **request):
        """Run a separate short-lived client through the actual Node private network."""
        source = (ROOT / "tools" / "node_pilot_probe.py").read_text(encoding="utf-8")
        result = self.compose("exec", "-T", "node", "python", "-c", source,
                              input=json.dumps(dict(request, action=action)))
        return json.loads(result)

    def rpc(self, method, request, *, service="runtime", authorized=False, expected="OK", wait_seconds=0):
        """Decode verified response bytes without emitting tokens or native payloads."""
        result = self.probe("rpc", method=method, service=service, authenticate_backend=authorized, wait_seconds=wait_seconds,
                            request=b64encode(request.SerializeToString()).decode("ascii"))
        assert result["status"] == expected, f"{method}: expected {expected}, got {result['status']}"
        if expected == "OK":
            wire = admin if service == "admin" else runtime
            return getattr(wire, method + "Response").FromString(b64decode(result["response"], validate=True))


    def cleanup(self):
        """Remove resources and verify no matching project containers/networks/volumes remain."""
        self.compose("down", "--volumes", "--remove-orphans", "--timeout", "10")
        for noun in ("container", "network", "volume"):
            result = subprocess.check_output(
                [*self.docker, noun, "ls", "-q", "--filter", "label=com.docker.compose.project=" + self.project],
                cwd=ROOT, env=self.environment, timeout=20, text=True,
            )
            if result.strip():
                raise RuntimeError(f"Disposable {noun} cleanup incomplete")
        for port in (self.grpc_port, self.http_port, self.backend_port):
            with socket.socket() as probe:
                if probe.connect_ex(("127.0.0.1", port)) == 0:
                    raise RuntimeError("A disposable listener remains reachable")
        print("Cleanup verified: exact Compose project resources and loopback listeners absent", flush=True)


@contextmanager
def _phase(name):
    """Identify the current assertion or state transition."""
    print(name, flush=True)
    yield


def _node_status(fixture, expected):
    """Wait briefly for the actual in-network health endpoint, never replay an RPC."""
    deadline = time.monotonic() + 25
    while time.monotonic() < deadline:
        try:
            result = fixture.probe("http", method="GET", path="/health/ready")
            if result["status"] == expected:
                return json.loads(result["body"])
        except subprocess.CalledProcessError:
            pass
        time.sleep(0.25)
    print(fixture.compose("ps", "-a", "node"), flush=True)
    print(fixture.compose("logs", "--tail", "12", "node"), flush=True)
    raise AssertionError(f"Expected in-network Node HTTP status {expected} did not arrive")


def _run(f):
    """Trace proof, replacement, real-time heartbeat/expiry and fail-closed recovery."""
    machine, node, agent, uid, credential = [uuid4() for _ in range(5)]
    private = ed25519.Ed25519PrivateKey.generate()
    public = private.public_key().public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)

    with _phase("Provision disposable PostgreSQL 17, explicit Alembic, Redis and synthetic public registry records"):
        f.check_topology()
        f.compose("up", "-d", "db", "migrate", "redis")
        f.compose("wait", "migrate")
        assert f.sql("lighthouse_backend", "SHOW server_version_num;").startswith("17")
        assert f.redis("PING") == "PONG"
        assert f.redis("SET", "unrelated-fixture-key", "preserve") == "OK"
        f.sql("lighthouse_backend", f"""
        BEGIN;
        INSERT INTO machines (uid,name) VALUES ('{machine}','Synthetic Machine');
        INSERT INTO nodes (uid,machine_uid) VALUES ('{node}','{machine}');
        INSERT INTO agents (uid,name,description) VALUES ('{agent}','Synthetic Agent','');
        INSERT INTO agent_runtimes (uid,agent_uid,node_uid,name,integration_key,lifecycle)
            VALUES ('{uid}','{agent}','{node}','Synthetic Runtime','test','ENABLED');
        INSERT INTO runtime_credentials (uid,runtime_uid,public_key,created_datetime,saved_datetime)
            VALUES ('{credential}','{uid}',decode('{public.hex()}','hex'),now(),now());
        UPDATE agent_runtimes SET credential_ref='{credential}' WHERE uid='{uid}';
        COMMIT;
        """)
        f.compose("up", "-d", "--wait", "node", "backend")

    def authenticate():
        """Perform the real programmatic challenge/sign/proof exchange."""
        challenge = f.rpc("BeginAuthentication", runtime.BeginAuthenticationRequest(runtime_uid=str(uid)))
        request = runtime.AuthenticateRequest(runtime_uid=str(uid), challenge_uid=challenge.challenge_uid,
                                              signature=private.sign(challenge.payload))
        saved = f.rpc("Authenticate", request)
        assert saved.heartbeat_interval_seconds == 15
        assert saved.credential_uid == str(credential)
        return saved, request

    with _phase("Verify in-network HTTPS/MCP and authenticated Node proof: saved key is not possession"):
        status = _node_status(f, 200)
        assert status["postgres_ready"] and status["redis_ready"] and status["interfaces_ready"]
        f.rpc("GetStatus", admin.GetStatusRequest(), service="admin", expected="UNAUTHENTICATED")
        assert f.rpc("GetStatus", admin.GetStatusRequest(), service="admin", authorized=True).node.uid == str(node)
        assert f.backend_possession(uid) == "AWAITING_PROOF"
        assert f.probe("http", method="POST", path="/mcp", content="{}")["status"] == 401
        first, replay = authenticate()
        f.rpc("Authenticate", replay, expected="UNAUTHENTICATED")
        current, _ = authenticate()
        assert current.session_token != first.session_token
        f.rpc("GetAccess", runtime.GetAccessRequest(session_token=first.session_token), expected="UNAUTHENTICATED")
        assert f.backend_possession(uid) == "PROVEN"
        assert f.probe("mcp", token=current.session_token)["name"] == "Lighthouse Node"

    with _phase("Stop Backend; verify 15-second programmatic heartbeat and 60-second real expiry"):
        started = time.monotonic()
        f.compose("stop", "backend")
        assert not f.compose("ps", "-q", "--status", "running", "backend")
        if (elapsed := time.monotonic() - started) < 15:
            time.sleep(15 - elapsed)
        beat_request = runtime.HeartbeatRequest(session_token=current.session_token)
        result = f.rpc("Heartbeat", beat_request)
        observed = time.monotonic() - started
        renewed = result.access.expires_datetime.ToDatetime(tzinfo=UTC)
        remaining = (renewed - datetime.now(UTC)).total_seconds()
        assert 54 <= remaining <= 61, f"Unexpected renewed expiry window: {remaining}"
        assert renewed > current.expires_datetime.ToDatetime(tzinfo=UTC)
        print(f"Heartbeat observed after {observed:.2f}s; renewed TTL evidence {remaining:.2f}s remaining", flush=True)
        # Keep the actual in-network client attached during the entire wait.
        # An idle Windows-side wait can otherwise leave the WSL test unobserved.
        wait_seconds = remaining + 0.45
        f.rpc("Heartbeat", beat_request, expected="UNAUTHENTICATED", wait_seconds=wait_seconds)
        current, replay = authenticate()

    with _phase("Stop PostgreSQL with Redis running; deny all operations and preserve loss until explicit recovery"):
        f.compose("stop", "db")
        assert f.redis("PING") == "PONG"
        state = _node_status(f, 503)
        assert not state["postgres_ready"] and not state["ready"]
        for method, request in (
            ("BeginAuthentication", runtime.BeginAuthenticationRequest(runtime_uid=str(uid))),
            ("Authenticate", replay),
            ("GetAccess", runtime.GetAccessRequest(session_token=current.session_token)),
            ("Heartbeat", runtime.HeartbeatRequest(session_token=current.session_token)),
            ("Disconnect", runtime.DisconnectRequest(session_token=current.session_token)),
        ):
            f.rpc(method, request, expected="UNAVAILABLE")
        assert f.probe("http", method="POST", path="/mcp", content="{}", headers={
            "Authorization": "Bearer " + current.session_token,
        })["status"] == 503
        f.compose("up", "-d", "--wait", "db")
        f.rpc("GetAccess", runtime.GetAccessRequest(session_token=current.session_token), expected="UNAVAILABLE")
        f.sql("lighthouse_node", "UPDATE nodes SET desired_mode = 'SUSPENDED';")
        f.compose("restart", "node")
        assert _node_status(f, 200)["ready"]
        assert f.rpc("GetStatus", admin.GetStatusRequest(), service="admin",
                     authorized=True).desired_mode == admin.NODE_AVAILABILITY_SUSPENDED
        assert f.redis("GET", "unrelated-fixture-key") == "preserve"
        f.rpc("GetAccess", runtime.GetAccessRequest(session_token=current.session_token), expected="UNAUTHENTICATED")
        f.rpc("BeginAuthentication", runtime.BeginAuthenticationRequest(runtime_uid=str(uid)), expected="UNAUTHENTICATED")
        f.sql("lighthouse_node", "UPDATE nodes SET desired_mode = 'ENABLED';")
        fresh, _ = authenticate()
        assert fresh.runtime_uid == str(uid) and fresh.session_token != current.session_token
        disconnected = f.rpc("Disconnect", runtime.DisconnectRequest(session_token=fresh.session_token))
        assert disconnected.access.connection_state == runtime.CONNECTION_STATE_DISCONNECTING
        expiry_shift = (fresh.expires_datetime.ToDatetime(tzinfo=UTC)
                        - disconnected.access.expires_datetime.ToDatetime(tzinfo=UTC)).total_seconds()
        assert 0 <= expiry_shift < 0.001  # Redis stores milliseconds; disconnect did not extend expiry.

    print("Disposable in-network acceptance passed. Node host publication was not exercised.", flush=True)



def main():
    """Run only the opt-in synthetic Compose acceptance and always verify teardown."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--image", required=True, help="Locally built pilot application image")
    parser.add_argument("--postgres-image", required=True, help="Locally built pilot PostgreSQL image")
    parser.add_argument("--wsl", help="Optional Windows WSL distribution hosting the Docker engine")
    args = parser.parse_args()
    with TemporaryDirectory(prefix="lighthouse-node-pilot-") as temp:
        fixture = Fixture(Path(temp), args)
        try:
            _run(fixture)
        except subprocess.CalledProcessError as error:
            diagnostic = (error.stderr or "").strip().splitlines()
            reasons = [line.strip() for line in diagnostic
                       if any(word in line for word in ("AttributeError:", "NameError:", "TimeoutError:", "HTTPStatusError:"))]
            print("A disposable Docker command failed: " + (reasons[-1] if reasons else (diagnostic[-1] if diagnostic else str(error.returncode))),
                  file=sys.stderr, flush=True)
            raise SystemExit(1) from None
        finally:
            fixture.cleanup()


if __name__ == "__main__":
    main()
