"""Disposable round-trip setup, owned resources, and native fixture calls."""

from contextlib import ExitStack, contextmanager
import os
from pathlib import Path
import re
import secrets
import socket
import subprocess
import sys
import time
from uuid import uuid4

from alembic import command
from alembic.config import Config
from lighthouse.backend.communications.v1 import communications_pb2 as comm
from lighthouse.backend.participation.v1 import participation_pb2 as roles_wire
from lighthouse.backend.registry.v1 import registry_pb2 as registry
from lighthouse.common.v1 import communication_pb2 as common
import psycopg
from psycopg import sql
from sqlalchemy import create_engine
from sqlalchemy.engine import URL



ROOT = Path(__file__).resolve().parents[1]
_POSTGRES = "postgres:17.12-bookworm@sha256:1eff563f6c868b9b433566e9f3cf6e5c79fbd3b95bf70ec7277d376cdbfc50d7"
_REDIS = "redis:8.2.12-alpine@sha256:5e9ef054b1f251c142f0a53df4e3dba564aa7add60039bade65cf7e53cb8faa0"
_PORTS = (50051, 50052)


def _environment():
    """Exclude ordinary Lighthouse, Git, and Docker configuration from fixture children."""
    return {key: value for key, value in os.environ.items()
            if not key.upper().startswith(("LIGHTHOUSE_", "COMPOSE_", "DOCKER_", "GIT_CONFIG", "WSLENV"))}


def _require_ports():
    """Check fixed ports and select an unused loopback HTTP port for this fixture."""
    with ExitStack() as held:
        for port in _PORTS:
            probe = held.enter_context(socket.socket())
            probe.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            probe.bind(("127.0.0.1", port))
        http = held.enter_context(socket.socket())
        http.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        http.bind(("127.0.0.1", 0))
        http_port = http.getsockname()[1]
        if http_port == 8001:
            raise RuntimeError("Disposable HTTP port must not be the ordinary Node port")
        return http_port


def _wait(check, limit: float, label: str):
    """Wait for explicitly expected transient startup only."""
    deadline = time.monotonic() + limit
    while time.monotonic() < deadline:
        if value := check():
            return value
        time.sleep(0.25)
    raise RuntimeError(label)


@contextmanager
def _wsl_hold(wsl):
    """Keep the fixture's WSL instance alive until container teardown finishes."""
    client = subprocess.Popen(
        ["wsl.exe", "-d", wsl, "--exec", "/bin/cat"],
        env=_environment(), stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW,
    )
    operation_failed = False
    try:
        if client.poll() is not None:
            raise RuntimeError("Disposable WSL client exited before fixture setup")
        yield
        if client.poll() is not None:
            raise RuntimeError("Disposable WSL client exited before fixture teardown finished")
    except BaseException:
        operation_failed = True
        raise
    finally:
        try:
            try:
                client.stdin.close()
            finally:
                try:
                    exit_code = client.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    client.kill()
                    client.wait(timeout=5)
                    raise RuntimeError("Disposable WSL client did not exit on stdin close") from None
            if exit_code:
                raise RuntimeError(f"Disposable WSL client exited with code {exit_code}")
        except (OSError, RuntimeError, subprocess.SubprocessError) as cleanup:
            if not operation_failed:
                raise
            reason = str(cleanup) if isinstance(cleanup, RuntimeError) else type(cleanup).__name__
            print(f"WSL client cleanup failed: {reason}", file=sys.stderr, flush=True)


@contextmanager
def _container(wsl, name, port, image, args, env, *, image_args=()):
    """Use one uniquely named loopback-only disposable container and verify removal."""
    docker = ["wsl.exe", "-d", wsl, "--exec", "docker", "--context", "default"]

    def run(*values, timeout=40):
        """Do not print subprocess arguments or diagnostic data containing secrets."""
        result = subprocess.run([*docker, *values], env=env, capture_output=True, timeout=timeout, check=False, text=True)
        if result.returncode:
            raise RuntimeError("Disposable Docker command failed: " + values[0])
        return result.stdout.strip()

    run("run", "--pull=never", "-d", "--rm", "--name", name, "--publish", f"127.0.0.1::{port}", *args, image, *image_args)
    operation_failed = False
    try:
        bind = run("port", name, f"{port}/tcp")
        if not bind.startswith("127.0.0.1:"):
            raise RuntimeError("Disposable publication is not loopback-only")
        yield int(bind.rpartition(":")[2])
    except BaseException:
        operation_failed = True
        raise
    finally:
        try:
            run("stop", "-t", "3", name)
            # The container can still appear briefly while Docker completes --rm.
            deadline = time.monotonic() + 5
            name_filter = "name=^/" + re.escape(name) + "$"
            while (remaining := deadline - time.monotonic()) > 0:
                if not run("ps", "-aq", "--filter", name_filter, timeout=remaining):
                    break
                time.sleep(min(0.25, max(0, deadline - time.monotonic())))
            else:
                raise RuntimeError("Disposable container removal could not be confirmed")
        except (RuntimeError, OSError, subprocess.SubprocessError) as cleanup:
            if not operation_failed:
                raise
            reason = str(cleanup) if isinstance(cleanup, RuntimeError) else type(cleanup).__name__
            print(f"Docker cleanup failed for {name}: {reason}", file=sys.stderr, flush=True)
        else:
            print(f"Removed disposable container {name}", flush=True)


def _provision(port, admin):
    """Create actual restricted application principals and a synthetic Project."""
    def ready():
        """Wait until the test PG listener accepts authenticated connections."""
        try:
            return psycopg.connect(host="127.0.0.1", port=port, dbname="postgres", user="postgres",
                                   password=admin, autocommit=True, connect_timeout=2)
        except psycopg.OperationalError:
            return None

    passwords = {role: secrets.token_hex(24) for role in ("lighthouse_backend", "lighthouse_node", "lighthouse_migrate")}
    with _wait(ready, 20, "Disposable PostgreSQL did not become ready") as connection:
        if connection.info.server_version // 10000 != 17:
            raise RuntimeError("Disposable PostgreSQL version is not 17")
        for name, password in passwords.items():
            connection.execute(sql.SQL("CREATE ROLE {} LOGIN NOINHERIT PASSWORD {}").format(
                sql.Identifier(name), sql.Literal(password),
            ))
        connection.execute("CREATE DATABASE lighthousedb")
    with psycopg.connect(host="127.0.0.1", port=port, dbname="lighthousedb", user="postgres", password=admin,
                         autocommit=True, connect_timeout=2) as connection:
        connection.execute("REVOKE ALL ON SCHEMA public FROM PUBLIC")
        connection.execute("GRANT USAGE, CREATE ON SCHEMA public TO lighthouse_migrate")
        connection.execute("GRANT USAGE ON SCHEMA public TO lighthouse_backend, lighthouse_node")
    urls = {
        role: URL.create("postgresql+psycopg", username=role, password=password,
                         host="127.0.0.1", port=port, database="lighthousedb")
        for role, password in passwords.items()
    }
    schema = create_engine(urls["lighthouse_migrate"], hide_parameters=True)
    project_uid, account_uid = uuid4(), uuid4()
    try:
        with schema.begin() as connection:
            config = Config(str(ROOT / "alembic.ini"))
            config.attributes["connection"] = connection
            command.upgrade(config, "head")
        with psycopg.connect(host="127.0.0.1", port=port, dbname="lighthousedb", user="lighthouse_migrate",
                             password=passwords["lighthouse_migrate"], autocommit=True) as connection:
            connection.execute("""
                INSERT INTO repo_accounts (uid, github_id, login, account_type, label)
                VALUES (%s, 100, 'fixture', 'user', 'Disposable Lighthouse')
            """, (account_uid,))
            connection.execute("""
                INSERT INTO projects (uid, repo_account_uid, github_repository_id, github_repository, name, description)
                VALUES (%s, %s, 200, 'fixture/localhost', 'Disposable Codex round trip', '')
            """, (project_uid, account_uid))
    finally:
        schema.dispose()
    return urls, str(project_uid)


@contextmanager
def _process(command_line, environment, log_path):
    """Run only an owned fixture child, close it in a finite cleanup window."""
    with log_path.open("w+", encoding="utf-8") as log:
        process = subprocess.Popen(command_line, cwd=ROOT, env=environment, stdin=subprocess.DEVNULL,
                                   stdout=log, stderr=subprocess.STDOUT, creationflags=subprocess.CREATE_NO_WINDOW)
        try:
            yield process
        finally:
            if process.poll() is None:
                result = subprocess.run(["taskkill.exe", "/PID", str(process.pid), "/T", "/F"],
                                        capture_output=True, timeout=8, check=False)
                process.wait(timeout=5)
                if result.returncode and process.poll() is None:
                    raise RuntimeError("Fixture child tree termination could not be confirmed")
    if process.poll() is None:
        raise RuntimeError("Fixture child termination unconfirmed")


def _rpc(method, request, metadata):
    """Invoke one protected operation with a finite deadline and no retries."""
    return method(request, metadata=metadata, timeout=15)


def _save_key(executable, runtime, directory, env):
    """Use the existing protected Rust save operation for manual provisioning."""
    target = directory / f"{runtime}.pem"
    subprocess.run([str(executable), "--ignored", "--exact", "native_enrollment::tests::native_round_trip"],
                   cwd=ROOT, env=env | {"LIGHTHOUSE_TEST_NATIVE_DESTINATION": str(directory),
                                       "LIGHTHOUSE_TEST_NATIVE_RUNTIME_UID": runtime},
                   capture_output=True, timeout=45, check=True)
    if not target.is_file():
        raise RuntimeError("Actual enrolled disposable key is missing")
    return target


def _send(client, project, role, content, metadata):
    """Prepare and commit one Owner input and verify exact replay returns the same UID."""
    prepared = _rpc(client.PrepareMessage, comm.PrepareMessageRequest(draft=common.MessageDraft(
        project_uid=project, recipient=common.Participant(project_role_uid=role), content=content,
    )), metadata).message
    request = comm.SubmitMessageRequest(message=prepared)
    first = _rpc(client.SubmitMessage, request, metadata).envelope
    if _rpc(client.SubmitMessage, request, metadata).envelope.message != first.message:
        raise RuntimeError("Identical Owner retry did not preserve Message identity")
    return first.message.uid


def _history(client, project, metadata):
    """Read retained authoritative evidence through the native Owner proxy."""
    return _rpc(client.GetConversation, comm.GetConversationRequest(project_uid=project, limit=50), metadata).entries


def _role(reg, roles, project, agent, name, integration, md):
    """Register the fixture Runtime using its provider label and assign a permitted role."""
    known = _rpc(reg.RegisterRuntime, registry.RegisterRuntimeRequest(
        agent_uid=agent, name=name, integration_key=integration,
    ), md).snapshot
    uid = next(item.uid for item in known.runtimes if item.name == name)
    role = _rpc(roles.CreateRole, roles_wire.CreateRoleRequest(
        project_uid=project, name=name, permissions=["message.send", "message.read", "message.acknowledge"],
    ), md).role
    assignment = _rpc(roles.AssignRole, roles_wire.AssignRoleRequest(project_role_uid=role.uid, runtime_uid=uid), md)
    # Use the assignment response, or fail without substituting another synthetic identity.
    return uid, role.uid, assignment.assignment.uid
