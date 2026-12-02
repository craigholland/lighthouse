"""Run two disposable signed Runtime clients on KEVEN and WSL, never the live stack."""

import argparse
from contextlib import ExitStack
from hashlib import sha256
import json
from pathlib import Path
from queue import Queue
import socket
import subprocess
from tempfile import TemporaryDirectory
from threading import Thread
from time import monotonic, sleep
from uuid import uuid4

from exercise import Client

SOURCE = Path(__file__).resolve().parent
CHECKOUT = SOURCE.parents[1]
CADDY = "caddy:2.11.9-alpine@sha256:003a97808e781aa9f7e75cc2f43d34d461099031faf5e20faefb9f61126836f0"
PG = "postgres:17-bookworm@sha256:1eff563f6c868b9b433566e9f3cf6e5c79fbd3b95bf70ec7277d376cdbfc50d7"
HOST = "runtime-pass3-fixture.invalid"


def firewall_scope():
    """Compare full read-only firewall scope without persisting or displaying it."""
    args = ("netsh", "advfirewall", "firewall", "show", "rule", "name=all", "verbose")
    return sha256(subprocess.check_output(args, timeout=15)).hexdigest()


class Bridge:
    """Bound local fixture RPC with anonymous stdin/stdout, not files or shell strings."""

    def __init__(self, resources, args):
        self._process = subprocess.Popen(args, text=True, encoding="utf-8", errors="replace",
                                         stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        resources.callback(self.close)
        self._output = Queue(maxsize=16)

        def read():
            for line in self._process.stdout:
                self._output.put(line)
            self._output.put("")

        Thread(target=read, daemon=True).start()
        if not self._reply().get("ready"):
            raise RuntimeError("Fixture bridge did not report ready")

    def _reply(self):
        line = self._output.get(timeout=20)
        if not line or len(line) > 65536:
            raise RuntimeError("Fixture bridge closed or sent oversized response")
        payload = json.loads(line)
        if "failed" in payload:
            raise RuntimeError(f"Fixture bridge error: {payload['failed']}")
        return payload

    def __call__(self, **command):
        self._process.stdin.write(json.dumps(command) + "\n")
        self._process.stdin.flush()
        return self._reply()

    def close(self):
        if not self._process.stdin.closed:
            self._process.stdin.close()
        try:
            self._process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            self._process.kill()
            self._process.wait(timeout=5)
        finally:
            self._process.stdout.close()


class Stack:
    """Allocate only named disposable containers, separate networks and a temporary root."""

    def __init__(self, resources, workspace, options):
        self.resources, self.workspace, self.image = resources, workspace, options.python_image
        self.wsl = ("wsl", "-d", options.distribution, "--")
        self.tag = "lhwire-" + uuid4().hex[:12]
        self.password = self.tag + "-disposable"
        self.postgres, self.backend, self.caddy = (self.tag + "-" + role for role in ("pg", "api", "caddy"))
        self.storage, self.proxy, self.edge = (self.tag + "-" + role for role in ("db", "proxy", "ingress"))
        self.origin = ""
        self.deps = self.lex(options.deps) if options.deps else None
        self.root, self.checkout, self.source = map(self.lex, (workspace, CHECKOUT, SOURCE))

    def lex(self, path):
        """Translate one already resolved local fixture path."""
        return subprocess.check_output((*self.wsl, "wslpath", "-a", path.resolve().as_posix()),
                                       text=True, timeout=10).strip()

    def docker(self, *args, payload=None, check=True, timeout=40):
        """Use only the provided dispatcher selected for this disposable run."""
        process = subprocess.run((*self.wsl, "docker", *args), input=payload, timeout=timeout,
                                 stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8")
        if check and process.returncode:
            diagnostic = process.stderr[-2500:].replace(self.password, "[fixture credential]")
            raise RuntimeError(f"Fixture Docker {args[0]} failed: {diagnostic}")
        return process

    def container_cleanup(self, name):
        """Remove only the named synthetic container and verify it no longer exists."""
        self.docker("rm", "-f", name, check=False)
        assert self.docker("inspect", name, check=False).returncode != 0

    def network_cleanup(self, name):
        """Remove only the named bridge after its synthetic processes are gone."""
        self.docker("network", "rm", name)
        assert self.docker("network", "inspect", name, check=False).returncode != 0

    def mount(self, source, target, *, writable=False):
        return ("--mount", f"type=bind,src={source},dst={target}" + ("" if writable else ",readonly"))

    def env(self, **settings):
        return tuple(item for key, val in settings.items() for item in ("-e", f"{key}={val}"))

    def wait_pg(self):
        """Wait only for the nominated fixture PostgreSQL and assert its major."""
        deadline = monotonic() + 25
        while monotonic() < deadline:
            if self.docker("exec", self.postgres, "pg_isready", "-h", "127.0.0.1",
                           "-U", "postgres", check=False).returncode == 0:
                break
            sleep(.25)
        else:
            raise RuntimeError("Disposable PostgreSQL did not become ready")
        output = self.docker("exec", self.postgres, "psql", "-U", "postgres", "-d", "lighthousedb",
                             "-Atc", "SHOW server_version_num").stdout.strip()
        if int(output) // 10000 != 17:
            raise RuntimeError("Fixture requires actual PostgreSQL 17")
        print("PostgreSQL numeric version:", output, flush=True)

    def python(self, *arguments):
        """Build a disposable container invocation using fixed reviewed sources."""
        overlays = self.mount(self.deps, "/deps") if self.deps else ()
        return (*self.env(PYTHONPATH="/deps:/lighthouse", PYTHONDONTWRITEBYTECODE="1",
                          FIXTURE_TAG=self.tag, FIXTURE_PORT=self.port),
                *overlays, *self.mount(self.source, "/harness"),
                "--workdir", "/lighthouse", "--entrypoint", "python", self.image, *arguments)

    def repo_mounts(self):
        """Mount only source and migrations, never the live installation or Git credentials."""
        return tuple(arg for entry in ("src/backend", "migrations", "alembic.ini") for arg in
                     self.mount(f"{self.checkout}/{entry}", f"/lighthouse/{entry}"))

    def url(self, user):
        """Return only the synthetic per-run test account pointed at the new bridge alias."""
        return f"postgresql+psycopg://{user}:{self.password}@fixture-pg/lighthousedb"

    def admin(self, action, data):
        """Mutate/read fixture state via admin services, never direct Runtime endpoints."""
        result = self.docker("exec", "-i", self.backend, "python", "/harness/backend.py", action,
                             payload=json.dumps(data))
        return json.loads(result.stdout)

    def powershell(self, action):
        """Use only the Windows process and directory selected for this session."""
        return ("pwsh", "-NoProfile", "-File", str(SOURCE / "client.ps1"), action,
                str(self.workspace), self.tag, str(self.port))

    def initialize(self):
        """Prepare ephemeral TLS and PostgreSQL, before starting the actual entrypoint."""
        with socket.socket() as source:
            source.bind(("127.0.0.1", 0))
            self.port = source.getsockname()[1]
        self.origin = f"https://{HOST}:{self.port}"
        for name, internal in ((self.storage, True), (self.proxy, True), (self.edge, False)):
            self.docker("network", "create", *(("--internal",) if internal else ()), name)
            self.resources.callback(self.network_cleanup, name)
        subprocess.run(self.powershell("create"), check=True, timeout=20)
        self.docker("run", "--rm", "--pull=never", "--network", "none",
                    *self.mount(self.root, "/fixture", writable=True), *self.python("/harness/pki.py"))
        self.docker("run", "-d", "--pull=never", "--name", self.postgres, "--network", self.storage,
                    "--network-alias", "fixture-pg", "--tmpfs", "/var/lib/postgresql/data:rw",
                    *self.env(POSTGRES_PASSWORD=self.password, POSTGRES_DB="lighthousedb"), PG)
        self.resources.callback(self.container_cleanup, self.postgres)
        self.wait_pg()
        sql = (f"CREATE ROLE lighthouse_runtime WITH LOGIN PASSWORD '{self.password}'; "
               "GRANT EXECUTE ON FUNCTION pg_catalog.pg_control_system() TO lighthouse_runtime;")
        self.docker("exec", self.postgres, "psql", "-U", "postgres", "-d", "lighthousedb",
                    "-v", "ON_ERROR_STOP=1", "-c", sql)
        self.docker("run", "--rm", "--pull=never", "--network", self.storage, *self.repo_mounts(),
                    *self.env(LIGHTHOUSE_DATABASE_URL=self.url("postgres"), LIGHTHOUSE_ENVIRONMENT="test"),
                    *self.python("-m", "alembic", "upgrade", "head"))

    def start(self):
        """Compose the actual paired CLI and candidate Caddyfile without host backend access."""
        (self.workspace / "state").mkdir()
        self.docker("run", "-d", "--pull=never", "--name", self.backend, "--network", self.storage,
                    *self.repo_mounts(), *self.mount(self.root + "/state", "/state", writable=True),
                    *self.mount(self.root + "/internal", "/tls"),
                    *self.mount(self.root + "/edge/ca.pem", "/trust/machine-ca.pem"),
                    *self.mount(self.root + "/edge/admitted/machine.pem", "/trust/machine.pem"),
                    *self.mount(self.root + "/edge/admitted/linux.pem", "/trust/linux.pem"),
                    *self.env(LIGHTHOUSE_DATABASE_URL=self.url("lighthouse_runtime"), LIGHTHOUSE_ENVIRONMENT="test",
                              LIGHTHOUSE_API_HOST="0.0.0.0", LIGHTHOUSE_API_PORT="8000",
                              LIGHTHOUSE_API_CERT_FILE="/tls/server.pem", LIGHTHOUSE_API_KEY_FILE="/tls/server.key",
                              LIGHTHOUSE_OWNER_CONTROL_FILE="/state/control.json", LIGHTHOUSE_RUNTIME_ORIGIN=self.origin,
                              LIGHTHOUSE_MACHINE_CA_FILE="/trust/machine-ca.pem",
                              LIGHTHOUSE_PROXY_LEAF_FILE="/tls/allowed-proxy.pem"),
                    *self.python("/harness/backend.py", "serve"))
        self.resources.callback(self.stop_backend)
        self.docker("network", "connect", "--alias", "backend", self.proxy, self.backend)
        defaults = {"certificate": "server.pem", "private_key": "server.key", "client_ca": "ca.pem"}
        self.docker("run", "-d", "--pull=never", "--name", self.caddy, "--network", self.edge,
                    "--network-alias", "fixture-edge", "--read-only", "--user", "10002:10002",
                    "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
                    "--tmpfs", "/run/caddy:rw,uid=10002,gid=10002,mode=0700",
                    "--tmpfs", "/var/log/caddy:rw,uid=10002,gid=10002,mode=0700",
                    "--tmpfs", "/data:rw,uid=10002,gid=10002,mode=0700",
                    "--tmpfs", "/config:rw,uid=10002,gid=10002,mode=0700",
                    "-p", f"127.0.0.1:{self.port}:8443",
                    *self.mount(f"{self.checkout}/docker/caddy/Caddyfile.runtime", "/etc/caddy/Caddyfile"),
                    *self.mount(f"{self.root}/edge/admitted", "/run/lighthouse/clients"),
                    *(arg for target, source in (("lan_" + key, value) for key, value in defaults.items())
                      for arg in self.mount(f"{self.root}/edge/{source}", f"/run/secrets/{target}")),
                    *(arg for target, source in (("backend_ca", "backend-ca.pem"),
                                                 ("proxy_client_certificate", "proxy.pem"),
                                                 ("proxy_client_key", "proxy.key"))
                      for arg in self.mount(f"{self.root}/edge/{source}", f"/run/secrets/{target}")),
                    *self.env(LIGHTHOUSE_LAN_HOST=HOST), CADDY)
        self.resources.callback(self.container_cleanup, self.caddy)
        self.docker("network", "connect", self.proxy, self.caddy)
        assert not self.docker("port", self.backend).stdout.strip()
        assert self.docker("port", self.caddy, "8443/tcp").stdout.strip() == f"127.0.0.1:{self.port}"
        print(f"Caddy only at 127.0.0.1:{self.port}; TLS name {HOST}; backend 8000/8001 and DB unpublished",
              flush=True)
        result = self.docker("exec", self.backend, "python", "/harness/backend.py", "seed")
        return json.loads(result.stdout)

    def stop_backend(self):
        """Use actual SIGTERM and verify the pair stopped before removing only this container."""
        try:
            start = monotonic()
            self.docker("stop", "-t", "12", self.backend)
            code = self.docker("inspect", "--format", "{{.State.ExitCode}}", self.backend).stdout.strip()
            if code != "0":
                raise RuntimeError(f"Paired backend exited with status {code}")
            print(f"Actual paired backend SIGTERM shutdown {monotonic() - start:.2f}s", flush=True)
        finally:
            self.container_cleanup(self.backend)

    def run_clients(self, targets):
        """Drive both selected transports using only the public Caddy path."""
        from shutil import copyfile
        copyfile(SOURCE / "Transport.cs", self.workspace / "Transport.cs")
        windows = Bridge(self.resources, self.powershell("serve"))
        linux = self.tag + "-client"
        self.resources.callback(self.container_cleanup, linux)
        tools = Bridge(self.resources, (*self.wsl, "docker", "run", "--rm", "-i", "--pull=never", "--name", linux,
            "--network", self.edge, *self.mount(self.root + "/edge/ca.pem", "/fixture/edge/ca.pem"),
            *self.mount(self.root + "/edge/admitted/linux.pem", "/fixture/edge/admitted/linux.pem"),
            *self.mount(self.root + "/linux-signing.key", "/fixture/linux-signing.key"),
            *self.mount(self.root + "/linux-machine.key", "/fixture/linux-machine.key"),
            *self.python("/harness/wire_tools.py")))
        for platform, transport, spki_file in (
            ("windows", windows, "runtime.spki"), ("linux", tools, "linux.spki"),
        ):
            Client(platform, transport, tools, targets[platform],
                   (self.workspace / spki_file).read_bytes(), self.admin).run()
        logs = self.docker("logs", self.backend)
        assert logs.stdout.count("Fixture withheld committed Session result") == 4
        print("Verified four post-commit losses: create and replacement per platform", flush=True)


def main():
    """Require explicit disposable execution; no live default bindings."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--distribution", required=True)
    parser.add_argument("--python-image", required=True)
    parser.add_argument("--deps", type=Path, help="Optional directory of pinned Linux fixture-only dependencies")
    args = parser.parse_args()
    if args.deps is not None and not args.deps.is_dir():
        parser.error("Pinned fixture dependency directory is absent")
    before = firewall_scope()
    try:
        with TemporaryDirectory(prefix="lhwire-") as directory, ExitStack() as resources:
            stack = Stack(resources, Path(directory), args)
            mode = subprocess.check_output((*stack.wsl, "wslinfo", "--networking-mode"), text=True, timeout=10).strip()
            if mode != "mirrored":
                raise RuntimeError("KEVEN proof requires existing WSL mirrored networking")
            print("WSL mode:", mode, flush=True)
            # Register cleanup before the first CNG creation, including partial failures.
            resources.callback(lambda: subprocess.run(stack.powershell("cleanup"), check=True, timeout=20))
            stack.initialize()
            targets = stack.start()
            stack.run_clients(targets)
        print("PASS: named Docker fixtures, TLS files and Windows keys removed", flush=True)
    finally:
        assert firewall_scope() == before, "Windows firewall/source scope changed during fixture"
        print("Windows firewall/source scope unchanged", flush=True)


if __name__ == "__main__":
    main()
