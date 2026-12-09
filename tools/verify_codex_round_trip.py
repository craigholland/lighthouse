"""Bounded KEVEN Codex conversation proof using disposable PG17 and Redis only."""

import argparse
from contextlib import ExitStack, contextmanager, suppress
import json
from pathlib import Path
import re
import secrets
import ssl
import subprocess
import sys
import tempfile
from urllib.request import urlopen
from uuid import uuid4

import grpc
import psycopg
from lighthouse.backend.communications.v1 import communications_pb2 as comm
from lighthouse.backend.communications.v1.communications_pb2_grpc import CommunicationsServiceStub
from lighthouse.backend.participation.v1 import participation_pb2 as roles
from lighthouse.backend.participation.v1.participation_pb2_grpc import ProjectParticipationServiceStub
from lighthouse.backend.registry.v1 import registry_pb2 as registry
from lighthouse.backend.registry.v1.registry_pb2_grpc import RegistryServiceStub
from lighthouse.common.v1 import communication_pb2 as common

from src.backend.infrastructure.database.sqlalchemy.session import Database
from src.backend.services.api.communication_wire import CLIENT_SIZES
from src.backend.services.api.native_communications import NodeOwnerClient
from src.backend.services.api.native_grpc import enrollment_server
from tests.test_registry_enrollment_pg import _certificate
from tools.round_trip_fixture import (
    ROOT, _POSTGRES, _REDIS, _container, _environment, _history, _process, _provision, _require_ports,
    _rpc, _save_key, _send, _wait, _wsl_hold,
)


def _runtime(client, permission_client, project, agent_uid, name, metadata):
    """Register a native Runtime and explicitly assign its own ProjectRole."""
    known = _rpc(client.RegisterRuntime, registry.RegisterRuntimeRequest(
        agent_uid=agent_uid, name=name, integration_key="codex",
    ), metadata).snapshot
    runtime_uid = next(value.uid for value in known.runtimes if value.name == name)
    role = _rpc(permission_client.CreateRole, roles.CreateRoleRequest(
        project_uid=project, name=name, permissions=["message.send", "message.read", "message.acknowledge"],
    ), metadata).role
    _rpc(permission_client.AssignRole, roles.AssignRoleRequest(
        project_role_uid=role.uid, runtime_uid=runtime_uid,
    ), metadata)
    return runtime_uid, role.uid


@contextmanager
def _record_operation(artifacts, root):
    """Retain sanitized operation and child evidence before child teardown."""
    labels = {
        "Independent Node stopped before readiness",
        "Independent Node readiness not confirmed",
        "Codex A adapter stopped before corroborating the round trip",
        "No complete attributable Owner/Codex A round trip in the bounded window",
    }
    outcome = "Owner/Codex A round trip confirmed"
    try:
        yield
    except BaseException as error:
        outcome = type(error).__name__
        if isinstance(error, grpc.RpcError):
            outcome += f": {error.code().name}"
        elif isinstance(error, RuntimeError) and str(error) in labels:
            outcome += f": {error}"
        raise
    finally:
        (artifacts / "operation.txt").write_text(outcome + "\n", encoding="utf-8")
        pattern = re.compile(
            r"(?:Dedicated Codex context|Confirmed input acceptance): [0-9a-f-]{36}"
            r"|Codex Runtime stopped at Node RPC: [A-Z_]+"
            r"|Codex Runtime stopped: (?:check local provisioning and verified TLS"
            r"|Codex App Server (?:could not start|request outcome is unknown|is unavailable or needs operator attention"
            r"|rejected the request|input boundary closed)"
            r"|Codex request exceeds the frame limit"
            r"|Retained Lighthouse input (?:could not be established|does not match this offer)"
            r"|Codex context identity could not be confirmed"
            r"|Dedicated Codex context identity could not be established"
            r"|Retained Codex input history is (?:unavailable|incomplete)"
            r"|Host input acceptance is uncertain; the original attempt remains pending)"
        )
        lines = []
        for name in ("node.log", "codex-a.log"):
            with suppress(OSError):
                with (root / name).open(encoding="utf-8", errors="replace") as log:
                    lines.extend(f"{name}: {line.strip()}" for line in log if pattern.fullmatch(line.strip()))
        (artifacts / "child-markers.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")


def _phase(args, root, pg_port, redis_port, redis_password, pg_password, *, http_port):
    """Compose real local services and ask one dedicated Codex context for a harmless reply."""
    urls, project = _provision(pg_port, pg_password)
    workspace = root / "read-only-demo"
    workspace.mkdir()
    key_directory = root / "runtime-keys"
    key_directory.mkdir()
    certificate, key = _certificate()
    ca = root / "fixture-ca.pem"
    ca.write_bytes(certificate)
    key_path = root / "fixture-tls-key"
    key_path.write_bytes(key)
    owner_token, node_token = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
    owner_file, node_file, redis_file = (root / name for name in ("owner-bearer", "node-bearer", "redis-secret"))
    for file, value in ((owner_file, owner_token), (node_file, node_token), (redis_file, redis_password)):
        file.write_text(value, encoding="ascii")
    transport = grpc.ssl_channel_credentials(root_certificates=certificate)
    metadata = (("authorization", "Bearer " + owner_token),)
    env = _environment()
    node_env = env | {
        "LIGHTHOUSE_DATABASE_URL": urls["lighthouse_node"].render_as_string(hide_password=False),
        "LIGHTHOUSE_NODE_TLS_CERT_FILE": str(ca), "LIGHTHOUSE_NODE_TLS_KEY_FILE": str(key_path),
        "LIGHTHOUSE_NODE_SERVICE_TOKEN_FILE": str(node_file), "LIGHTHOUSE_NODE_REDIS_PASSWORD_FILE": str(redis_file),
        "LIGHTHOUSE_NODE_REDIS_HOST": "127.0.0.1", "LIGHTHOUSE_NODE_REDIS_PORT": str(redis_port),
        "LIGHTHOUSE_NODE_HTTP_PORT": str(http_port),
    }
    backend_env = env | {"LIGHTHOUSE_ENROLLMENT_PORT": "50051", "LIGHTHOUSE_ENROLLMENT_CA_FILE": str(ca),
                         "LIGHTHOUSE_ENROLLMENT_TOKEN_FILE": str(owner_file)}
    backend = Database(urls["lighthouse_backend"])
    try:
        with ExitStack() as processes, _record_operation(args.artifacts, root):
            node_channel = processes.enter_context(grpc.secure_channel("localhost:50052", transport, options=CLIENT_SIZES))
            service = NodeOwnerClient(node_channel, node_token)
            processes.enter_context(enrollment_server(
                backend, "127.0.0.1:50051", certificate=certificate, private_key=key,
                token=owner_token.encode("ascii"), node_owner=service,
            ))
            channel = processes.enter_context(grpc.secure_channel("localhost:50051", transport, options=CLIENT_SIZES))
            reg, assignments = RegistryServiceStub(channel), ProjectParticipationServiceStub(channel)
            messages = CommunicationsServiceStub(channel)
            _rpc(reg.InitializeLocalInstallation, registry.InitializeLocalInstallationRequest(machine_name="KEVEN fixture"), metadata)
            agent = _rpc(reg.RegisterAgent, registry.RegisterAgentRequest(name="Codex disposable"), metadata).snapshot.agents[0]
            runtime, role = _runtime(reg, assignments, project, agent.uid, "Codex A", metadata)
            saved = _save_key(args.native_enrollment_exe, runtime, key_directory, backend_env)
            node = processes.enter_context(_process(
                [sys.executable, "-m", "src.backend.services.lighthouse_node"], node_env, root / "node.log",
            ))

            def ready():
                """Use verified HTTPS readiness, not process existence."""
                if node.poll() is not None:
                    raise RuntimeError("Independent Node stopped before readiness")
                try:
                    with urlopen(f"https://localhost:{http_port}/health/ready",
                                 context=ssl.create_default_context(cafile=str(ca)), timeout=2) as result:
                        return result.status == 200
                except OSError:
                    return False

            _wait(ready, 20, "Independent Node readiness not confirmed")
            adapter = processes.enter_context(_process([
                sys.executable, "-m", "src.backend.infrastructure.adapters.codex_runtime",
                "--codex-executable", str(args.codex_executable), "--codex-home", str(args.codex_home),
                "--workspace", str(workspace), "--target", "localhost:50052", "--ca-file", str(ca),
                "--runtime-uid", runtime, "--key-file", str(saved),
            ], env, root / "codex-a.log"))
            nonce = "Lighthouse-check-" + uuid4().hex[:10]
            uid = _send(messages, project, role,
                        f"For this disposable round trip: explicitly acknowledge reading this input, then send "
                        f"one role-addressed reply to the Owner with the reply-to UID and exact content {nonce}. "
                        f"Use only Lighthouse tools. For sending the reply use the single local Owner participant.", metadata)

            def proved():
                """Require the original correlated READ and the exact attributable reply."""
                history = _history(messages, project, metadata)
                input_entry = next((entry for entry in history if entry.envelope.message.uid == uid), None)
                reply = next((entry for entry in history if entry.envelope.message.reply_to_uid == uid and
                              entry.envelope.message.content == nonce and entry.HasField("submission") and
                              entry.submission.runtime_uid == runtime and entry.envelope.message.recipient.WhichOneof(
                                  "reference",
                              ) == "owner"), None)
                related = [entry for entry in history if entry.envelope.message.reply_to_uid == uid]
                snapshot = {
                    "original_uid": uid,
                    "status": common.MessageStatus.Name(input_entry.envelope.status) if input_entry is not None else None,
                    "read_recorded": input_entry is not None and input_entry.envelope.HasField("read_datetime"),
                    "attempts": [{"runtime_uid": attempt.runtime_uid, "correlation_uid": attempt.correlation_uid,
                                  "role_assignment_uid": attempt.role_assignment_uid}
                                 for attempt in input_entry.attempts] if input_entry is not None else [],
                    "replies": [{"uid": entry.envelope.message.uid,
                                 "reply_to_uid": entry.envelope.message.reply_to_uid,
                                 "runtime_uid": entry.submission.runtime_uid,
                                 "recipient_kind": entry.envelope.message.recipient.WhichOneof("reference"),
                                 "exact_expected_reply": entry == reply} for entry in related],
                }
                (args.artifacts / "owner-journal.json").write_text(json.dumps(snapshot, indent=2), encoding="utf-8")
                if adapter.poll() is not None:
                    raise RuntimeError("Codex A adapter stopped before corroborating the round trip")
                if (input_entry is not None and any(attempt.runtime_uid == runtime for attempt in input_entry.attempts)
                        and input_entry.envelope.status == common.MESSAGE_STATUS_READ and reply is not None):
                    print(f"Owner/Codex A confirmed: original {uid}, reply {reply.envelope.message.uid}", flush=True)
                    return True
                return False

            _wait(proved, 120, "No complete attributable Owner/Codex A round trip in the bounded window")
    finally:
        backend.dispose()


def main():
    """Perform one explicitly requested first-context attempt without an automatic retry."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--wsl", default="Ubuntu-22.04")
    parser.add_argument("--codex-executable", type=Path, required=True)
    parser.add_argument("--codex-home", type=Path, required=True)
    parser.add_argument("--native-enrollment-exe", type=Path, required=True)
    parser.add_argument("--artifacts", type=Path, required=True)
    args = parser.parse_args()
    if sys.platform != "win32" or args.artifacts.exists():
        parser.error("KEVEN Windows and a fresh named evidence directory are required")
    http_port = _require_ports()
    print(f"Disposable Node HTTP loopback: {http_port}", flush=True)
    args.artifacts.mkdir()
    suffix = uuid4().hex[:12]
    (args.artifacts / "fixture-suffix.txt").write_text(suffix + "\n", encoding="ascii")
    postgres = secrets.token_hex(32)
    redis_secret = secrets.token_hex(32)
    env = _environment() | {"POSTGRES_PASSWORD": postgres, "WSLENV": "POSTGRES_PASSWORD"}
    try:
        with _wsl_hold(args.wsl), tempfile.TemporaryDirectory(prefix="lighthouse-mvp04b-") as home:
            folder = Path(home)
            redis_file = folder / "redis.conf"
            redis_file.write_text(f"requirepass {redis_secret}\nsave \"\"\nappendonly no\n", encoding="ascii")
            redis_path = subprocess.check_output([
                "wsl.exe", "-d", args.wsl, "--exec", "wslpath", "-a", redis_file.as_posix(),
            ], timeout=20, text=True).strip()
            # Redis uses only its generated private configuration mount.
            args_redis = ["--mount", f"type=bind,source={redis_path},target=/usr/local/etc/redis/redis.conf,readonly"]
            with _container(args.wsl, "lighthouse-dot-m04b-pg-" + suffix, 5432, _POSTGRES,
                            ["--env", "POSTGRES_PASSWORD"], env) as pg:
                with _container(args.wsl, "lighthouse-dot-m04b-redis-" + suffix, 6379, _REDIS,
                                args_redis, _environment(), image_args=("redis-server", "/usr/local/etc/redis/redis.conf")) as redis:
                    _phase(args, folder, pg, redis, redis_secret, postgres, http_port=http_port)
    except (OSError, RuntimeError, grpc.RpcError, subprocess.SubprocessError, psycopg.Error) as error:
        reason = str(error) if isinstance(error, RuntimeError) else type(error).__name__
        args.artifacts.joinpath("result.txt").write_text(reason + "\n", encoding="utf-8")
        raise SystemExit(reason) from None
    args.artifacts.joinpath("result.txt").write_text("Owner/Codex A round trip confirmed\n", encoding="utf-8")


if __name__ == "__main__":
    main()
