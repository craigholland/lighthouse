"""Lead-operated disposable Dot/Codex acceptance using the existing private tunnel."""

import argparse
import asyncio
from contextlib import ExitStack, suppress
import hashlib
import logging
from pathlib import Path
import socket
import ssl
import subprocess
import sys
import tempfile
from unittest.mock import patch
from urllib.request import urlopen

import grpc
from lighthouse.backend.communications.v1.communications_pb2_grpc import CommunicationsServiceStub
from lighthouse.backend.participation.v1.participation_pb2_grpc import ProjectParticipationServiceStub
from lighthouse.backend.registry.v1.registry_pb2_grpc import RegistryServiceStub

from src.backend.infrastructure.adapters import dot_runtime as adapter
from src.backend.infrastructure.database.sqlalchemy.session import Database
from src.backend.services.api.communication_wire import CLIENT_SIZES
from src.backend.services.api.native_communications import NodeOwnerClient
from src.backend.services.api.native_grpc import enrollment_server
from tests.test_registry_enrollment_pg import _certificate
from tools import round_trip_evidence as evidence
from tools import round_trip_fixture as f


_CUT = "Lighthouse disposable Dot callback cut"
_MARKERS = {"Dot authenticated", "Dot heartbeat renewed", "Dot subscription verified",
            "Dot subscription ended", "Dot controlled callback cut"}


def _observe_child(args):
    """Run the real adapter; the only injected failure is the designated callback cut."""
    logging.disable(logging.CRITICAL)
    auth, heartbeat = adapter.RuntimeNodeClient.authenticate, adapter.RuntimeNodeClient.heartbeat
    subscribe, unsubscribe, post = adapter.DotEvents.subscribe, adapter.DotEvents.unsubscribe, adapter.post_signed

    async def authenticate(client, uid, key):
        """Observe fresh authentication without retaining its bearer."""
        token = await auth(client, uid, key)
        print("Dot authenticated", flush=True)
        return token

    async def renew(client, token):
        """Record real Node renewal, not Dot reasoning."""
        await heartbeat(client, token)
        print("Dot heartbeat renewed", flush=True)

    async def add(events, ctx, params):
        """Record an actual provider callback verification."""
        result = await subscribe(events, ctx, params)
        print("Dot subscription verified", flush=True)
        return result

    async def remove(events, ctx, params):
        """Record only the transition that actually removed the selected subscription."""
        active = events.current()
        result = await unsubscribe(events, ctx, params)
        if active is not None and events.current() is None:
            print("Dot subscription ended", flush=True)
        return result

    async def send(url, secret, sub, event_id, payload, **options):
        """Cut a single designated offer after durable Node claim and before external I/O."""
        if not options.get("verification") and payload["data"]["message"]["content"] == _CUT:
            print("Dot controlled callback cut", flush=True)
            raise TimeoutError("Controlled callback cut")
        return await post(url, secret, sub, event_id, payload, **options)

    config = adapter.Configuration("localhost:50052", str(adapter.identity(args.runtime_uid)),
        adapter.identity(args.context_uid), args.key_file, args.ca_file, args.transport_token_file, args.mcp_port)
    with patch.object(adapter.RuntimeNodeClient, "authenticate", authenticate), patch.object(
        adapter.RuntimeNodeClient, "heartbeat", renew,
    ), patch.object(adapter.DotEvents, "subscribe", add), patch.object(
        adapter.DotEvents, "unsubscribe", remove,
    ), patch.object(adapter, "post_signed", send):
        try:
            asyncio.run(adapter._run(config))
        except (Exception, SystemExit):
            raise SystemExit("Disposable Dot adapter could not continue") from None


def _dot_markers(path):
    """Keep only exact predeclared evidence lines, once and in observed order."""
    with suppress(OSError):
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
        return list(dict.fromkeys(line for line in lines if line in _MARKERS))
    return []


def _has_marker(path, marker):
    """Read only the allowlisted fixed marker or existing Codex context evidence."""
    if marker == "Dedicated Codex context":
        return any(line.startswith(marker + ": ") for line in evidence._markers(path))
    return marker in _dot_markers(path)


def _wait_marker(child, path, marker, timeout=120):
    """Wait for one exact owned child stage; never restart automatically."""
    def reached():
        """Require the child still to be alive and report only the named milestone."""
        if child.poll() is not None:
            raise RuntimeError("Disposable adapter stopped before " + marker)
        return _has_marker(path, marker)
    f._wait(reached, timeout, "Disposable adapter did not reach " + marker)


def _readiness(child, http, ca):
    """Wait for that Node process's CA-verified readiness endpoint."""
    trust = ssl.create_default_context(cafile=str(ca))

    def ready():
        """Treat only a 200 from the owned Node over TLS as ready."""
        if child.poll() is not None:
            raise RuntimeError("Disposable Node stopped before readiness")
        with suppress(OSError):
            with urlopen(f"https://localhost:{http}/health/ready", context=trust, timeout=2) as response:
                return response.status == 200
        return False
    f._wait(ready, 25, "Disposable Node readiness not confirmed")


def _exchange(folder, root, project, messages, md, dot, codex):
    """Prove one Owner reply and a short attributed Dot/Codex exchange in the real journal."""
    nonce = "DOT_NODE_OK_" + f.uuid4().hex
    uid = f._send(messages, project, dot[1], "Disposable test: acknowledge READ and reply once to the Owner "
        f"using this Message UID as reply_to_uid. Use exactly: {nonce}", md)

    def owner():
        """Require explicit READ and one exact Owner-directed reply."""
        entries = evidence._snapshot(folder, root, "owner.json", messages, project, md)
        replies = [e for e in entries.values() if e.envelope.message.reply_to_uid == uid]
        if len(replies) > 1:
            raise RuntimeError("Disposable original has more than one reply")
        return evidence._read(entries.get(uid), dot) and len(replies) == 1 and evidence._reply(replies[0], uid, dot, nonce)
    f._wait(owner, 95, "Disposable Owner Dot exchange not confirmed")

    nonce = "DOT_CODEX_OK_" + f.uuid4().hex
    forwarded = ("Disposable test: acknowledge READ and reply only to the sender role. "
                 f"Use this Message UID as reply_to_uid and exact content: {nonce}")
    seed = f._send(messages, project, dot[1], f"Disposable test: acknowledge READ, then send one reply to role {codex[1]} "
        "using this Message UID as reply_to_uid. For its content copy only the following text. "
        "Acknowledge the Codex reply without sending anything else.\n\n" + forwarded, md)

    def pair():
        """Check both role addresses, attribution, reply-to and observed READ."""
        entries = evidence._snapshot(folder, root, "pair.json", messages, project, md)
        forward = [v for v in entries.values() if evidence._reply(v, seed, dot, forwarded, codex[1])]
        return (evidence._read(entries.get(seed), dot) and len(forward) == 1
                and evidence._read(forward[0], codex) and sum(
                    evidence._reply(e, forward[0].envelope.message.uid, codex, nonce, dot[1])
                    and evidence._read(e, dot) for e in entries.values()) == 1)
    f._wait(pair, 150, "Disposable Dot Codex role exchange not confirmed")
    return uid


def _view(args, root, phase, messages, project, md):
    """Write allowlisted journal evidence without raw content, callbacks or credentials."""
    return evidence._snapshot(args.artifacts, root, phase, messages, project, md)


def _dot_attempt(entry, dot, context_ref):
    """Check and project actual journal attribution, not configured intent."""
    if entry is None or len(entry.attempts) != 1:
        raise RuntimeError("Disposable Dot input did not retain exactly one attempt")
    attempt = entry.attempts[0]
    if (attempt.runtime_uid != dot[0] or attempt.role_assignment_uid != dot[2]
            or attempt.host_context_ref != context_ref or attempt.idempotent_acceptance
            or attempt.offer_count != 1 or not attempt.correlation_uid):
        raise RuntimeError("Disposable Dot attempt context or authority did not match")
    return {"message_uid": entry.envelope.message.uid, "runtime_uid": attempt.runtime_uid,
            "role_assignment_uid": attempt.role_assignment_uid, "correlation_uid": attempt.correlation_uid,
            "host_context_ref": attempt.host_context_ref, "idempotent_acceptance": attempt.idempotent_acceptance,
            "offer_count": attempt.offer_count}


def _restart(args, root, project, messages, md, dot, completed, held, pending, before):
    """Verify completed and uncertain records stay fixed while fresh authenticated READ advances pending."""
    if (not evidence._read(before.get(completed), dot)
            or before[held].envelope.status != f.common.MESSAGE_STATUS_PENDING
            or len(before[held].attempts) != 1 or before[held].attempts[0].offer_count != 1
            or before[pending].envelope.status != f.common.MESSAGE_STATUS_PENDING or before[pending].attempts):
        raise RuntimeError("Disposable pre-restart journal boundary not confirmed")

    def after():
        """Require exact prior records and one fresh correlated READ with no repeated reply."""
        entries = _view(args, root, "after-restart.json", messages, project, md)
        if entries.get(completed) != before[completed] or entries.get(held) != before[held]:
            raise RuntimeError("Disposable completed or uncertain attempt changed across restart")
        if sum(e.envelope.message.reply_to_uid == completed for e in entries.values()) != 1:
            raise RuntimeError("Disposable completed input reply count changed across restart")
        if any(e.envelope.message.reply_to_uid == pending for e in entries.values()):
            raise RuntimeError("Disposable READ-only restart input received a reply")
        return entries[pending] if evidence._read(entries.get(pending), dot) else None
    resumed = f._wait(after, 95, "Disposable post-restart pending READ not confirmed")
    context_ref = adapter.context_reference(adapter.identity(args.context_uid))
    return {"runtime_uid": dot[0], "context_uid": args.context_uid, "completed_uid": completed,
            "uncertain_uid": held, "unattempted_before_restart_uid": pending,
            "uncertain_fixture_cut": "after claim, before callback I/O",
            "attempts": {"completed": _dot_attempt(before[completed], dot, context_ref),
                         "held": _dot_attempt(before[held], dot, context_ref),
                         "resumed_pending": _dot_attempt(resumed, dot, context_ref)}}


def _phase(args, root, pg, redis, pg_password, redis_password, http):
    """Use one disposable PG/Redis pair and restart only the owned Node and Dot adapter."""
    urls, project = f._provision(pg, pg_password)
    keys, workspace = (root / name for name in ("runtime-keys", "workspace"))
    keys.mkdir()
    workspace.mkdir()
    cert, private = _certificate()
    ca, key, owner_file, node_file, redis_file = (root / n for n in ("ca.pem", "tls-key", "owner", "node", "redis"))
    ca.write_bytes(cert)
    key.write_bytes(private)
    owner_token, node_token = f.secrets.token_urlsafe(32), f.secrets.token_urlsafe(32)
    for path, value in ((owner_file, owner_token), (node_file, node_token), (redis_file, redis_password)):
        path.write_text(value, encoding="ascii")
    env = f._environment()
    node_env = env | {
        "LIGHTHOUSE_DATABASE_URL": urls["lighthouse_node"].render_as_string(hide_password=False),
        "LIGHTHOUSE_NODE_TLS_CERT_FILE": str(ca), "LIGHTHOUSE_NODE_TLS_KEY_FILE": str(key),
        "LIGHTHOUSE_NODE_SERVICE_TOKEN_FILE": str(node_file), "LIGHTHOUSE_NODE_REDIS_PASSWORD_FILE": str(redis_file),
        "LIGHTHOUSE_NODE_REDIS_HOST": "127.0.0.1", "LIGHTHOUSE_NODE_REDIS_PORT": str(redis),
        "LIGHTHOUSE_NODE_HTTP_PORT": str(http),
    }
    backend_env = env | {"LIGHTHOUSE_ENROLLMENT_PORT": "50051", "LIGHTHOUSE_ENROLLMENT_CA_FILE": str(ca),
                         "LIGHTHOUSE_ENROLLMENT_TOKEN_FILE": str(owner_file)}
    md = (("authorization", "Bearer " + owner_token),)
    tls = grpc.ssl_channel_credentials(root_certificates=cert)
    backend = Database(urls["lighthouse_backend"])
    try:
        with ExitStack() as stack:
            node_channel = stack.enter_context(grpc.secure_channel("localhost:50052", tls, options=CLIENT_SIZES))
            stack.enter_context(enrollment_server(backend, "127.0.0.1:50051", certificate=cert,
                private_key=private, token=owner_token.encode("ascii"), node_owner=NodeOwnerClient(node_channel, node_token)))
            owner = stack.enter_context(grpc.secure_channel("localhost:50051", tls, options=CLIENT_SIZES))
            reg = RegistryServiceStub(owner)
            roles, messages = ProjectParticipationServiceStub(owner), CommunicationsServiceStub(owner)
            f._rpc(reg.InitializeLocalInstallation, f.registry.InitializeLocalInstallationRequest(machine_name="MVP-10 fixture"), md)
            agents = f._rpc(reg.RegisterAgent, f.registry.RegisterAgentRequest(name="Dot"), md).snapshot
            dot = f._role(reg, roles, project, next(a.uid for a in agents.agents if a.name == "Dot"),
                                 "Dot disposable", "dot", md)
            agents = f._rpc(reg.RegisterAgent, f.registry.RegisterAgentRequest(name="Codex"), md).snapshot
            codex = f._role(reg, roles, project, next(a.uid for a in agents.agents if a.name == "Codex"),
                                   "Codex disposable", "codex", md)
            dkey = f._save_key(args.native_enrollment_exe, dot[0], keys, backend_env)
            ckey = f._save_key(args.native_enrollment_exe, codex[0], keys, backend_env)
            dot_argv = [sys.executable, "-m", "tools.verify_dot_round_trip", "--runtime-uid", dot[0],
                "--context-uid", args.context_uid, "--key-file", str(dkey), "--ca-file", str(ca),
                "--mcp-port", str(args.mcp_port), "--transport-token-file", str(args.transport_token_file)]
            node_argv = [sys.executable, "-m", "src.backend.services.lighthouse_node"]
            with ExitStack() as first:
                node = first.enter_context(f._process(node_argv, node_env, root / "node.log"))
                _readiness(node, http, ca)
                codex_child = first.enter_context(f._process([
                    sys.executable, "-m", "src.backend.infrastructure.adapters.codex_runtime",
                    "--codex-executable", str(args.codex_executable), "--codex-home", str(args.codex_home),
                    "--workspace", str(workspace), "--target", "localhost:50052", "--ca-file", str(ca),
                    "--runtime-uid", codex[0], "--key-file", str(ckey),
                ], env, root / "codex.log"))
                initial_log = root / "dot-initial.log"
                child = first.enter_context(f._process(dot_argv, env, initial_log))
                _wait_marker(child, initial_log, "Dot authenticated", 20)
                evidence._write(args.artifacts, "subscribe-initial.json", {
                    "runtime_uid": dot[0], "context_uid": args.context_uid, "mcp_port": args.mcp_port,
                })
                _wait_marker(child, initial_log, "Dot subscription verified")
                _wait_marker(child, initial_log, "Dot heartbeat renewed", 20)
                _wait_marker(codex_child, root / "codex.log", "Dedicated Codex context", 45)
                completed = _exchange(args.artifacts, root, project, messages, md, dot, codex)
                held = f._send(messages, project, dot[1], _CUT, md)
                _wait_marker(child, initial_log, "Dot controlled callback cut", 20)
                evidence._write(args.artifacts, "unsubscribe-before-restart.json", {"cut_uid": held})
                _wait_marker(child, initial_log, "Dot subscription ended")
                pending = f._send(messages, project, dot[1],
                    "Disposable restart test: explicitly acknowledge READ only; do not send a reply.", md)
                before = _view(args, root, "before-restart.json", messages, project, md)
            with ExitStack() as second:
                node = second.enter_context(f._process(node_argv, node_env, root / "node-restarted.log"))
                _readiness(node, http, ca)
                resumed_log = root / "dot-resumed.log"
                resumed = second.enter_context(f._process(dot_argv, env, resumed_log))
                _wait_marker(resumed, resumed_log, "Dot authenticated", 20)
                evidence._write(args.artifacts, "subscribe-after-restart.json", {
                    "runtime_uid": dot[0], "context_uid": args.context_uid, "mcp_port": args.mcp_port,
                })
                _wait_marker(resumed, resumed_log, "Dot subscription verified")
                _wait_marker(resumed, resumed_log, "Dot heartbeat renewed", 20)
                acceptance = _restart(args, root, project, messages, md, dot, completed, held, pending, before)
                evidence._write(args.artifacts, "unsubscribe-final.json", {"pending_uid": pending})
                _wait_marker(resumed, resumed_log, "Dot subscription ended")
                acceptance["dot_markers"] = {"initial": _dot_markers(initial_log), "resumed": _dot_markers(resumed_log)}
                evidence._write(args.artifacts, "acceptance.json", acceptance)
    finally:
        backend.dispose()


def _ports(dot_port):
    """Prove the operator-selected private MCP port is initially unused."""
    http = f._require_ports()
    if dot_port in (http, 50051, 50052, 8001) or not 1024 <= dot_port <= 65535:
        raise ValueError("Select a distinct disposable MCP port")
    with socket.socket() as hold:
        hold.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        hold.bind(("127.0.0.1", dot_port))
    return http


def main():
    """Operate one fixture using explicit Lead paths; no provider credential is loaded."""
    parser = argparse.ArgumentParser(description=__doc__)
    for flag in ("artifacts", "native-enrollment-exe", "codex-executable", "codex-home", "key-file",
                 "ca-file", "transport-token-file"):
        parser.add_argument(f"--{flag}", type=Path)
    parser.add_argument("--runtime-uid")
    parser.add_argument("--context-uid", required=True)
    parser.add_argument("--mcp-port", required=True, type=int)
    parser.add_argument("--wsl", default="Ubuntu-22.04")
    args = parser.parse_args()
    args.context_uid = str(adapter.identity(args.context_uid))
    if args.runtime_uid:
        _observe_child(args)
        return
    if (sys.platform != "win32" or not all((args.artifacts, args.native_enrollment_exe, args.codex_executable,
            args.codex_home, args.transport_token_file)) or args.artifacts.exists()
            or args.transport_token_file.resolve().is_relative_to(adapter._ROOT)):
        parser.error("Use Windows, explicit fixture paths, a protected operator token and fresh evidence")
    args.artifacts.mkdir()
    suffix = f.uuid4().hex[:12]
    try:
        http = _ports(args.mcp_port)
        evidence._write(args.artifacts, "source.json", {
            "source": subprocess.check_output(["git", "rev-parse", "HEAD"], text=True, timeout=5).strip(),
            "driver_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
            "mcp_port": args.mcp_port, "node_http_port": http, "container_suffix": suffix,
        })
        pg_password, redis_password = f.secrets.token_hex(32), f.secrets.token_hex(32)
        with f._wsl_hold(args.wsl), tempfile.TemporaryDirectory(prefix="lighthouse-mvp10b-") as home:
            path = Path(home) / "redis.conf"
            path.write_text(f'requirepass {redis_password}\nsave ""\nappendonly no\n', encoding="ascii")
            mount = subprocess.check_output(
                ["wsl.exe", "-d", args.wsl, "--exec", "wslpath", "-a", path.as_posix()], text=True, timeout=20,
            ).strip()
            env = f._environment()
            with f._container(args.wsl, "lighthouse-m10b-pg-" + suffix, 5432, f._POSTGRES,
                              ["--env", "POSTGRES_PASSWORD"],
                              env | {"POSTGRES_PASSWORD": pg_password, "WSLENV": "POSTGRES_PASSWORD"}) as pg:
                with f._container(args.wsl, "lighthouse-m10b-redis-" + suffix, 6379, f._REDIS,
                                  ["--mount", f"type=bind,source={mount},target=/etc/fixture-redis.conf,readonly"],
                                  env, image_args=("redis-server", "/etc/fixture-redis.conf")) as redis:
                    _phase(args, Path(home), pg, redis, pg_password, redis_password, http)
    except Exception as error:
        detail = error.code().name if isinstance(error, grpc.RpcError) else None
        if isinstance(error, RuntimeError) and str(error).startswith("Disposable "):
            detail = str(error)
        evidence._write(args.artifacts, "result.json", {"error_type": type(error).__name__, "detail": detail})
        raise SystemExit("Disposable Dot acceptance did not complete; inspect scoped evidence") from None
    evidence._write(args.artifacts, "result.json", {"result": "passed", "scoped_fixture_teardown_completed": True})


if __name__ == "__main__":
    main()
