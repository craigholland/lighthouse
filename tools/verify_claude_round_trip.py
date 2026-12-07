"""Lead-operated disposable Claude/Codex acceptance. Never run with ordinary Lighthouse data."""

import argparse
import asyncio
from contextlib import ExitStack, suppress
from datetime import UTC, datetime
import hashlib
import json
from math import isfinite
import os
from pathlib import Path
import re
import ssl
import subprocess
import sys
import tempfile
from unittest.mock import patch
from urllib.request import urlopen

from src.backend.infrastructure.adapters import claude_runtime as adapter
from tools import verify_codex_round_trip as f


_API_ENV = "LIGHTHOUSE_FIXTURE_CLAUDE_API_KEY"
_CUT = "Lighthouse-fixture-receipt-cut"
_READ = f.common.MESSAGE_STATUS_READ
_DELIVERED = f.common.MESSAGE_STATUS_DELIVERED


def _write(folder, name, value):
    """Persist only caller-projected nonsecret fixture metadata."""
    (folder / name).write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")


def _markers(path):
    """Return only verified adapter identifiers and fixture-defined marker lines."""
    pattern = (r"(?:Dedicated (?:Claude|Codex) context|Confirmed input acceptance|Receipt cut)"
               r": [a-f0-9-]{36}|Fresh Claude Runtime authentication: [a-f0-9-]{36}|Node heartbeat renewed while input SDK turn pending"
               r"|History-only reoffer: [a-f0-9-]{36} query_count_delta=0 exact_retained_inputs=1")
    with suppress(OSError):
        return [line for line in path.read_text(encoding="utf-8", errors="replace").splitlines()
                if re.fullmatch(pattern, line)]
    return []


def _child(args):
    """Run exactly the real adapter with a fixture-only heartbeat observer and receipt cut."""
    api_key = os.environ.pop(_API_ENV, "")
    if not api_key or args.artifacts is None or not args.artifacts.is_dir():
        raise RuntimeError("Lead-supplied ephemeral credential and evidence directory are required")
    call, heartbeat, turn, accept = (adapter.RuntimeNodeClient.call, adapter.RuntimeNodeClient.heartbeat,
                                     adapter._turn, adapter.ClaudeGateway._accept)
    authenticate = adapter.RuntimeNodeClient.authenticate
    pending = delayed = cut = False
    cut_identity = None
    withheld_read_calls = 0
    costs = []
    query_count = 0

    async def observed_turn(sdk, host, text):
        """Mark actual SDK work and remember the one fixture-owned receipt to cut."""
        nonlocal pending, cut_identity, query_count
        query_count += 1
        pending = text.startswith("LIGHTHOUSE_INPUT ")
        try:
            if pending:
                payload = json.loads(text.removeprefix("LIGHTHOUSE_INPUT "))
                if payload["message"]["content"].startswith(_CUT):
                    cut_identity = payload["message"]["uid"], payload["correlation_uid"]
            result = await turn(sdk, host, text)
            cost = result.total_cost_usd
            costs.append({"query_number": query_count, "session_uid": str(adapter.identity(result.session_id)),
                          "is_input_query": pending, "is_error": result.is_error,
                          "sdk_total_cost_usd": cost if isinstance(cost, (int, float)) and isfinite(cost) else None})
            _write(args.artifacts, "sdk-cost-" + ("resume" if args.session_uid else "initial") + ".json", costs)
            return result
        finally:
            pending = False

    async def observed_authentication(client, uid, key):
        """Record successful new authentication without retaining its Session bearer."""
        token = await authenticate(client, uid, key)
        print(f"Fresh Claude Runtime authentication: {uid}", flush=True)
        return token

    async def observed_heartbeat(client, token):
        """Emit a fixed marker only if a successful Node renewal overlapped SDK work."""
        began_pending = pending
        await heartbeat(client, token)
        if began_pending and pending:
            print("Node heartbeat renewed while input SDK turn pending", flush=True)

    async def observed_call(client, method, request, token):
        """Hold the first actual READ briefly and cut only the designated positive receipt."""
        nonlocal delayed, cut, withheld_read_calls
        if method == "Acknowledge":
            if args.session_uid is None and request.milestone == 1 and pending and not delayed:
                delayed = True
                await asyncio.sleep(17)
            if args.session_uid is None and (request.message_uid, request.correlation_uid) == cut_identity:
                if request.milestone == 1:
                    withheld_read_calls += 1
                    return {"error": "Receipt intentionally withheld in disposable fixture"}
                print(f"Receipt cut: {request.message_uid}", flush=True)
                cut = True
                _write(args.artifacts, "receipt-cut.json", {"uid": request.message_uid,
                       "correlation_uid": request.correlation_uid, "withheld_read_calls": withheld_read_calls,
                       "withheld_delivered_calls": 1})
                raise RuntimeError("Fixture withheld one positive delivery receipt")
        if pending and cut_identity is not None:
            return {"error": "Tools are not executed during the disposable receipt cut"}
        return await call(client, method, request, token)

    async def observed_accept(gateway, offer):
        """Require a single exact supported retained input and no query on the reoffer."""
        before = query_count
        result = await accept(gateway, offer)
        if offer.offer_count > 1 and result is not None:
            rows = await asyncio.to_thread(gateway.sdk.get_session_messages, gateway.session_uid,
                                           directory=str(gateway.config.workspace))
            matching = sum(adapter.retained_receipt(offer, gateway.session_uid, [row]) is not None for row in rows)
            if query_count != before or matching != 1:
                raise RuntimeError("Reoffer did not preserve the single exact retained input")
            print(f"History-only reoffer: {offer.message.uid} query_count_delta=0 exact_retained_inputs=1", flush=True)
        return result

    config = adapter.Configuration(args.home, args.workspace, args.key_file, args.ca_file, "localhost:50052",
                                   args.runtime_uid, args.model, args.max_budget_usd, args.session_uid)
    with patch.object(adapter.RuntimeNodeClient, "authenticate", observed_authentication), patch.object(
        adapter.RuntimeNodeClient, "call", observed_call,
    ), patch.object(
        adapter.RuntimeNodeClient, "heartbeat", observed_heartbeat,
    ), patch.object(adapter, "_turn", observed_turn), patch.object(adapter.ClaudeGateway, "_accept", observed_accept):
        try:
            asyncio.run(adapter._run(config, api_key))
        except Exception:
            raise SystemExit(23 if cut else 1) from None


def _role(reg, roles, project, agent, name, integration, md):
    """Register the fixture Runtime using its provider label and assign a permitted role."""
    known = f._rpc(reg.RegisterRuntime, f.registry.RegisterRuntimeRequest(
        agent_uid=agent, name=name, integration_key=integration,
    ), md).snapshot
    uid = next(item.uid for item in known.runtimes if item.name == name)
    role = f._rpc(roles.CreateRole, f.roles.CreateRoleRequest(
        project_uid=project, name=name, permissions=["message.send", "message.read", "message.acknowledge"],
    ), md).role
    assignment = f._rpc(roles.AssignRole, f.roles.AssignRoleRequest(project_role_uid=role.uid, runtime_uid=uid), md)
    # Use the assignment response, or fail without substituting another synthetic identity.
    return uid, role.uid, assignment.assignment.uid


def _phase(args, root, pg, redis, pg_password, redis_password, api_key, http):
    """Compose existing disposable database, enrollment, native proxy, Node and transports."""
    urls, project = f._provision(pg, pg_password)
    key_folder, workspace, claude_home = (root / name for name in ("runtime-keys", "workspace", "claude"))
    for directory in (key_folder, workspace, claude_home):
        directory.mkdir()
    certificate, private = f._certificate()
    ca, key, owner_file, node_file, redis_file = (root / n for n in ("ca.pem", "tls-key", "owner", "node", "redis"))
    ca.write_bytes(certificate)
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
    tls = f.grpc.ssl_channel_credentials(root_certificates=certificate)
    backend = f.Database(urls["lighthouse_backend"])
    try:
        with ExitStack() as stack:
            node_channel = stack.enter_context(f.grpc.secure_channel("localhost:50052", tls, options=f.CLIENT_SIZES))
            stack.enter_context(f.enrollment_server(
                backend, "127.0.0.1:50051", certificate=certificate, private_key=private,
                token=owner_token.encode("ascii"), node_owner=f.NodeOwnerClient(node_channel, node_token),
            ))
            owner = stack.enter_context(f.grpc.secure_channel("localhost:50051", tls, options=f.CLIENT_SIZES))
            reg, roles, messages = f.RegistryServiceStub(owner), f.ProjectParticipationServiceStub(owner), f.CommunicationsServiceStub(owner)
            f._rpc(reg.InitializeLocalInstallation, f.registry.InitializeLocalInstallationRequest(machine_name="MVP-09 fixture"), md)
            claude_agent = f._rpc(reg.RegisterAgent, f.registry.RegisterAgentRequest(name="Claude"), md).snapshot
            codex_agent = f._rpc(reg.RegisterAgent, f.registry.RegisterAgentRequest(name="Codex"), md).snapshot
            claude = _role(reg, roles, project, next(a.uid for a in claude_agent.agents if a.name == "Claude"),
                           "Claude disposable", "claude", md)
            codex = _role(reg, roles, project, next(a.uid for a in codex_agent.agents if a.name == "Codex"),
                          "Codex disposable", "codex", md)
            ckey = f._save_key(args.native_enrollment_exe, claude[0], key_folder, backend_env)
            xkey = f._save_key(args.native_enrollment_exe, codex[0], key_folder, backend_env)
            node = stack.enter_context(f._process(
                [sys.executable, "-m", "src.backend.services.lighthouse_node"], node_env, root / "node.log",
            ))

            def ready():
                """Require CA-verified application readiness of this exact child."""
                if node.poll() is not None:
                    raise RuntimeError("Disposable Node stopped before readiness")
                with suppress(OSError):
                    with urlopen(f"https://localhost:{http}/health/ready",
                                 context=ssl.create_default_context(cafile=str(ca)), timeout=2) as response:
                        return response.status == 200
                return False

            f._wait(ready, 25, "Disposable Node readiness not confirmed")
            codex_child = stack.enter_context(f._process([
                sys.executable, "-m", "src.backend.infrastructure.adapters.codex_runtime",
                "--codex-executable", str(args.codex_executable), "--codex-home", str(args.codex_home),
                "--workspace", str(workspace), "--target", "localhost:50052", "--ca-file", str(ca),
                "--runtime-uid", codex[0], "--key-file", str(xkey),
            ], env, root / "codex.log"))
            argv = [sys.executable, "-m", "tools.verify_claude_round_trip", "--runtime-uid", claude[0],
                    "--key-file", str(ckey), "--ca-file", str(ca), "--home", str(claude_home),
                    "--workspace", str(workspace), "--model", args.model, "--artifacts", str(args.artifacts),
                    "--max-budget-usd", str(args.max_budget_usd)]
            lead_env = env | {_API_ENV: api_key}
            scenario = (args.artifacts, root, project, messages, md, claude, codex, codex_child)
            with f._process(argv, lead_env, root / "claude.log") as child:
                context, cut_uid, correlation = _exchange(*scenario, child)
            with f._process([*argv, "--session-uid", context], lead_env, root / "resumed.log") as resumed:
                _recovery(*scenario, resumed, context, cut_uid, correlation)
    finally:
        backend.dispose()


def _snapshot(folder, root, label, messages, project, md):
    """Save latest journal identifiers and accepted scope without storing message text."""
    entries = {e.envelope.message.uid: e for e in f._history(messages, project, md)}
    rows = [{
        "uid": uid, "reply_to": e.envelope.message.reply_to_uid,
        "status": f.common.MessageStatus.Name(e.envelope.status),
        "delivered_utc": e.envelope.delivered_datetime.ToJsonString() if e.envelope.HasField("delivered_datetime") else None,
        "read_utc": e.envelope.read_datetime.ToJsonString() if e.envelope.HasField("read_datetime") else None,
        "submission": [e.submission.runtime_uid, e.submission.role_assignment_uid] if e.HasField("submission") else None,
        "attempts": [[a.runtime_uid, a.role_assignment_uid, a.correlation_uid, a.offer_count] for a in e.attempts],
    } for uid, e in entries.items()]
    _write(folder, label, {"time": datetime.now(UTC).isoformat(), "journal": rows, "markers": {
        name: _markers(root / f"{name}.log") for name in ("claude", "codex", "resumed")
    }})
    return entries


def _read(e, recipient):
    """Check READ and exact Runtime/role-assignment evidence."""
    return (e is not None and e.envelope.status == _READ and e.envelope.HasField("delivered_datetime")
            and e.envelope.HasField("read_datetime") and len(e.attempts) == 1
            and (e.attempts[0].runtime_uid, e.attempts[0].role_assignment_uid) == (recipient[0], recipient[2]))


def _reply(e, original, sender, content, role=None):
    """Check exact content, correlation to the source message, and role attribution."""
    msg = e.envelope.message
    addressed = (msg.recipient.WhichOneof("reference") == "owner" if role is None
                 else msg.recipient.project_role_uid == role)
    return (addressed and msg.reply_to_uid == original and msg.content == content and
            (e.submission.runtime_uid, e.submission.role_assignment_uid) == (sender[0], sender[2]))


def _exchange(folder, root, project, messages, md, claude, codex, codex_child, child):
    """Run Owner/Claude and one actual Claude-to-Codex-to-Claude exchange, then cut one receipt."""
    def ready():
        """Wait for both dedicated contexts or detect an early stop."""
        if child.poll() is not None or codex_child.poll() is not None:
            raise RuntimeError("An adapter stopped before its context was ready")
        if not any(line.startswith("Dedicated Codex context:") for line in _markers(root / "codex.log")):
            return None
        return next((line.split(": ", 1)[1] for line in _markers(root / "claude.log")
                     if line.startswith("Dedicated Claude context:")), None)

    context = f._wait(ready, 80, "Actual Claude/Codex contexts not confirmed")
    owner_nonce, codex_nonce = ("Fixture " + f.uuid4().hex[:12] for _ in range(2))
    owner_uid = f._send(messages, project, claude[1],
                        f"Fixture: explicitly acknowledge READ and send the Owner one reply-to this UID. "
                        f"The entire reply must be exactly: {owner_nonce}", md)

    def owner_pass():
        """Wait for explicit READ, attributed reply, and a real heartbeat inside the active turn."""
        entries = _snapshot(folder, root, "owner.json", messages, project, md)
        return (_read(entries.get(owner_uid), claude)
                and any(_reply(e, owner_uid, claude, owner_nonce) for e in entries.values())
                and "Node heartbeat renewed while input SDK turn pending" in _markers(root / "claude.log"))

    f._wait(owner_pass, 100, "Owner/Claude READ, attributed reply or in-turn heartbeat not confirmed")
    forwarded = (f"Fixture: explicitly acknowledge READ and reply once to the sender role with this input's UID "
                 f"as reply_to_uid. The entire reply must be exactly: {codex_nonce}")
    seed = f._send(messages, project, claude[1],
                   f"Fixture: acknowledge READ. Send one message to role {codex[1]} in project {project}, "
                   f"reply_to_uid this Owner message's uid; use the following text verbatim as its content. "
                   f"When the reply arrives acknowledge READ without sending another message.\n\n{forwarded}", md)

    def pair_pass():
        """Validate both attributed role-to-role hops and explicit receipt of the return."""
        entries = _snapshot(folder, root, "exchange.json", messages, project, md)
        forward = next((e for e in entries.values() if _reply(e, seed, claude, forwarded, codex[1])), None)
        return (_read(entries.get(seed), claude) and _read(forward, codex) and
                any(_reply(e, forward.envelope.message.uid, codex, codex_nonce, claude[1])
                    and _read(e, claude) for e in entries.values()))

    f._wait(pair_pass, 150, "Exact Claude/Codex role exchange not confirmed")
    uid = f._send(messages, project, claude[1], _CUT + ": Reply only with STOP. Do not use any tools for this input.", md)
    if child.wait(timeout=90) != 23 or f"Receipt cut: {uid}" not in _markers(root / "claude.log"):
        raise RuntimeError("Controlled positive receipt cut was not observed")
    entry = _snapshot(folder, root, "pre-restart.json", messages, project, md).get(uid)
    if entry is None or entry.envelope.HasField("delivered_datetime") or len(entry.attempts) != 1:
        raise RuntimeError("Expected one durable attempt with no positive milestone before restart")
    return context, uid, entry.attempts[0].correlation_uid


def _recovery(folder, root, project, messages, md, claude, _codex, _codex_child, resumed, context, uid, correlation):
    """Reauthenticate with the same Runtime, verify the reoffer, then retain only safe evidence."""
    def proved():
        """Verify original correlation, one retained input, and no model query on reoffer."""
        if resumed.poll() is not None:
            raise RuntimeError("Resumed Claude adapter stopped before reoffer confirmation")
        entry = _snapshot(folder, root, "restart.json", messages, project, md).get(uid)
        markers = _markers(root / "resumed.log")
        return (entry is not None and entry.envelope.status == _DELIVERED and len(entry.attempts) == 1
                and (entry.attempts[0].runtime_uid, entry.attempts[0].role_assignment_uid) == (claude[0], claude[2])
                and entry.attempts[0].offer_count > 1 and entry.attempts[0].correlation_uid == correlation
                and f"Fresh Claude Runtime authentication: {claude[0]}" in markers
                and f"Dedicated Claude context: {context}" in markers
                and f"History-only reoffer: {uid} query_count_delta=0 exact_retained_inputs=1" in markers)

    f._wait(proved, 150, "Same-context history-only reoffer was not confirmed")
    _write(folder, "acceptance.json", {"claude_session": context, "restart_input": uid,
                                      "retained_correlation": correlation, "reoffer_queries": 0})


def main():
    """Start exactly one bounded disposable fixture when launched by the Lead."""
    parser = argparse.ArgumentParser(description=__doc__)
    for flag in ("artifacts", "native-enrollment-exe", "codex-executable", "codex-home", "home", "workspace",
                 "key-file", "ca-file"):
        parser.add_argument(f"--{flag}", type=Path)
    parser.add_argument("--runtime-uid")
    parser.add_argument("--session-uid")
    parser.add_argument("--wsl", default="Ubuntu-22.04")
    parser.add_argument("--model", required=True)
    parser.add_argument("--max-budget-usd", type=float, required=True)
    args = parser.parse_args()
    if args.runtime_uid:
        _child(args)
        return
    if (sys.platform != "win32" or not all((args.artifacts, args.native_enrollment_exe, args.codex_executable,
                                          args.codex_home)) or args.artifacts.exists()
            or not 0 < args.max_budget_usd <= 0.5):
        parser.error("Use Windows, explicit fixture prerequisites, a fresh evidence path and a bounded SDK budget")
    api_key = os.environ.pop(_API_ENV, "")
    if not api_key:
        parser.error("Use an ephemeral credential supplied by the Lead launcher")
    args.artifacts.mkdir()
    suffix = f.uuid4().hex[:12]
    stage = "preflight"
    try:
        http = f._require_ports()
        _write(args.artifacts, "source.json", {
            "source": subprocess.check_output(["git", "rev-parse", "HEAD"], text=True, timeout=5).strip(),
            "driver_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
            "http_port": http, "container_suffix": suffix,
        })
        pg_password, redis_password = f.secrets.token_hex(32), f.secrets.token_hex(32)
        with f._wsl_hold(args.wsl), tempfile.TemporaryDirectory(prefix="lighthouse-mvp09b-") as home:
            path = Path(home) / "redis.conf"
            path.write_text(f'requirepass {redis_password}\nsave ""\nappendonly no\n', encoding="ascii")
            mount = subprocess.check_output(
                ["wsl.exe", "-d", args.wsl, "--exec", "wslpath", "-a", path.as_posix()], text=True, timeout=20,
            ).strip()
            env = f._environment()
            with f._container(args.wsl, "lighthouse-m09b-pg-" + suffix, 5432, f._POSTGRES,
                              ["--env", "POSTGRES_PASSWORD"],
                              env | {"POSTGRES_PASSWORD": pg_password, "WSLENV": "POSTGRES_PASSWORD"}) as pg:
                with f._container(args.wsl, "lighthouse-m09b-redis-" + suffix, 6379, f._REDIS,
                                  ["--mount", f"type=bind,source={mount},target=/etc/fixture-redis.conf,readonly"],
                                  env, image_args=("redis-server", "/etc/fixture-redis.conf")) as redis:
                    stage = "native fixture and exchanges"
                    _phase(args, Path(home), pg, redis, pg_password, redis_password, api_key, http)
            stage = "fixture teardown"
    except Exception as error:
        detail = error.code().name if isinstance(error, f.grpc.RpcError) else None
        if isinstance(error, RuntimeError):
            # Only fixed fixture labels are retained; do not include raw SDK or transport text.
            label = str(error)
            if re.fullmatch(r"[A-Za-z/ ,0-9-]{1,110}", label, re.ASCII) and label.startswith((
                "Disposable ", "An adapter ", "Actual Claude", "Owner/Claude ", "Exact Claude",
                "Controlled positive", "Expected one", "Resumed Claude", "Same-context ",
            )):
                detail = label
        _write(args.artifacts, "result.json", {"stage": stage, "error_type": type(error).__name__, "detail": detail})
        raise SystemExit("Disposable Claude acceptance did not complete; inspect scoped evidence") from None
    _write(args.artifacts, "result.json", {"result": "passed", "scoped_fixture_teardown_completed": True})


if __name__ == "__main__":
    main()
