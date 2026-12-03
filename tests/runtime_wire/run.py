"""Run two disposable signed Runtime clients on KEVEN and WSL, never the live stack."""

import argparse
import errno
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
from uuid import UUID, uuid4

from tests.runtime_wire.bounds import CLEANUP_SECONDS, bounded_cleanup, check_cleanup_steps, remaining
from tests.runtime_wire.exercise import Client

SOURCE = Path(__file__).resolve().parent
CHECKOUT = SOURCE.parents[1]
CADDY = "caddy:2.11.9-alpine@sha256:003a97808e781aa9f7e75cc2f43d34d461099031faf5e20faefb9f61126836f0"
PG = "postgres:17-bookworm@sha256:1eff563f6c868b9b433566e9f3cf6e5c79fbd3b95bf70ec7277d376cdbfc50d7"
HOST = "runtime-pass3-fixture.invalid"


def firewall_scope(*, timeout=15):
    """Compare full read-only firewall scope without persisting or displaying it."""
    args = ("netsh", "advfirewall", "firewall", "show", "rule", "name=all", "verbose")
    return sha256(subprocess.check_output(args, timeout=timeout)).hexdigest()


class Bridge:
    """Bound local fixture RPC with anonymous stdin/stdout, not files or shell strings."""

    def __init__(self, resources, args, *, deadline=lambda: float("inf")):
        self._deadline = deadline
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
        line = self._output.get(timeout=remaining(self._deadline(), 20))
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
        self.native_helper = options.native_helper
        self.journaled_client = options.journaled_client
        self.capacity = options.capacity
        self.diagnostic_capacity = options.capacity_diagnostic
        self.split_certificates = options.capacity if options.capacity_certificates == "separate" else 0
        self.wsl = ("wsl", "-d", options.distribution, "--")
        self.tag = "lhwire-" + uuid4().hex[:12]
        self.password = self.tag + "-disposable"
        self.postgres, self.backend, self.caddy = (self.tag + "-" + role for role in ("pg", "api", "caddy"))
        self.storage, self.proxy, self.edge = (self.tag + "-" + role for role in ("db", "proxy", "ingress"))
        self.origin = ""
        self.setup_deadline = monotonic() + 120 if self.capacity else float("inf")
        self.phase_deadline = float("inf")
        self.cleanup_deadline = float("inf")
        self.port = None
        if not self.capacity:
            self.translate_paths(options.deps)

    def translate_paths(self, dependencies):
        """Resolve fixture mounts only after capacity startup has verified WSL."""
        def translate(label, path):
            try:
                return self.lex(path)
            except (TimeoutError, OSError, subprocess.SubprocessError) as error:
                error.add_note(f"Fixture path translation failed: {label}")
                raise

        self.deps = translate("dependencies", dependencies) if dependencies else None
        self.root = translate("workspace", self.workspace)
        self.checkout = translate("checkout", CHECKOUT)
        self.source = translate("source", SOURCE)

    def hold_fixture_vm(self, seconds, *, register=True):
        """Keep the already selected WSL fixture running while Windows drives the edge."""
        # Background Linux services alone do not hold an interactive WSL session.
        # This bounded process changes no WSL settings and owns no network listeners.
        process = subprocess.Popen((*self.wsl, "timeout", str(seconds + 240), "cat"),
                                   stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                                   stderr=subprocess.DEVNULL)
        if register:
            self.resources.callback(self.close_fixture_vm_hold, process)
        return process

    def close_fixture_vm_hold(self, process):
        """Close the input pipe so the exact bounded WSL hold exits."""
        process.stdin.close()
        try:
            process.wait(timeout=self.cleanup_budget(5))
        except (subprocess.TimeoutExpired, TimeoutError):
            process.kill()
            process.wait(timeout=self.cleanup_budget(5))
            raise RuntimeError("Disposable WSL hold did not acknowledge closed input")

    def await_fixture_vm(self, process):
        """Allow one initial WSL readiness command within the original setup budget."""
        try:
            return self._read_fixture_boot(process, self.setup_deadline, 30)
        except (TimeoutError, OSError, subprocess.SubprocessError, RuntimeError, ValueError) as error:
            error.add_note("Initial disposable WSL boot-ID readiness failed")
            raise

    def check_fixture_vm(self, process, *, deadline=float("inf")):
        """Return the WSL boot ID with the ordinary ten-second ceiling."""
        return self._read_fixture_boot(process, min(deadline, self.setup_deadline), 10)

    def _read_fixture_boot(self, process, deadline, ceiling):
        """Require the owned hold to be alive on both sides of the boot-ID read."""
        if process.poll() is not None:
            raise RuntimeError("Disposable WSL hold exited before boot-ID read")
        boot_id = subprocess.check_output((*self.wsl, "cat", "/proc/sys/kernel/random/boot_id"),
                                          text=True, timeout=remaining(deadline, ceiling)).strip()
        if process.poll() is not None:
            raise RuntimeError("Disposable WSL hold exited during boot-ID read")
        return UUID(boot_id)

    def lex(self, path):
        """Translate one resolved fixture path within the ordinary setup step cap."""
        return subprocess.check_output((*self.wsl, "wslpath", "-a", path.resolve().as_posix()),
                                       text=True, timeout=remaining(self.setup_deadline, 10)).strip()

    def measurement_limits(self, start, drain):
        """Record the measured phase bounds; do not extend teardown if it overruns."""
        remaining(self.setup_deadline,120)
        self.setup_deadline = float("inf")
        self.phase_deadline = drain
        print(f"Fixture phase wall bound {drain-start:.0f}s plus up to {CLEANUP_SECONDS}s cleanup",
              flush=True)

    def cleanup_budget(self, ceiling):
        """Keep the existing step cap inside the shared teardown allowance."""
        return remaining(self.cleanup_deadline,ceiling)

    def cleanup_windows(self):
        """Delete and positively verify only this fixture's named CNG material."""
        subprocess.run(self.powershell("cleanup"),check=True,timeout=self.cleanup_budget(20))

    def _absent_docker_names(self, args, names):
        lines = self.docker(*args, "--format", "{{json .Name}}" if args[0]=="network" else "{{json .Names}}",
                            timeout=self.cleanup_budget(10)).stdout.splitlines()
        reported = [json.loads(line) for line in lines]
        if not all(isinstance(name,str) and name for name in reported):
            raise ValueError("Invalid fixture inventory")
        return "present" if names.intersection(reported) else "absent"

    def _windows_listener(self):
        if self.port is None:
            return "not_allocated"
        command = ("$ErrorActionPreference='Stop'; "
                   f"$ports=@(Get-NetTCPConnection -State Listen | Where-Object LocalPort -eq {self.port} "
                   "| Select-Object -ExpandProperty LocalPort); "
                   "@{ports=$ports} | ConvertTo-Json -Compress")
        raw = subprocess.check_output(("pwsh","-NoProfile","-NonInteractive","-Command",command),
                                      text=True,timeout=self.cleanup_budget(10))
        result = json.loads(raw)
        ports = result["ports"]
        if not isinstance(ports,list) or not all(type(port) is int and port==self.port for port in ports):
            raise ValueError("Invalid Windows listener inventory")
        return "present" if ports else "absent"

    def _wsl_listener(self):
        if self.port is None:
            return "not_allocated"
        output = subprocess.check_output((*self.wsl,"ss","-H","-ltn",f"sport = :{self.port}"),
                                         text=True,timeout=self.cleanup_budget(10))
        rows = [line.split() for line in output.splitlines() if line.strip()]
        if any(len(row)<5 or row[0]!="LISTEN" or not row[3].endswith(f":{self.port}") for row in rows):
            raise ValueError("Invalid WSL listener inventory")
        return "present" if rows else "absent"

    def _listener_probe(self):
        if self.port is None:
            return "not_allocated"
        with socket.socket() as probe:
            probe.settimeout(self.cleanup_budget(2))
            code = probe.connect_ex(("127.0.0.1",self.port))
        if code==0:
            return "present"
        if code in (errno.ECONNREFUSED,getattr(errno,"WSAECONNREFUSED",errno.ECONNREFUSED)):
            return "refused"
        return "indeterminate"

    def _firewall_comparison(self, before):
        after = firewall_scope(timeout=self.cleanup_budget(15))
        if before is None:
            return "missing_baseline"
        return "matched" if after==before else "changed"

    def teardown_checks(self, before):
        """Produce independent finite checks, with the probe supplemental to inventories."""
        return (
            ("docker_containers",lambda: self._absent_docker_names(
                ("ps","-a"),{self.postgres,self.backend,self.caddy})),
            ("docker_networks",lambda: self._absent_docker_names(
                ("network","ls"),{self.storage,self.proxy,self.edge})),
            ("windows_listener",self._windows_listener),
            ("wsl_listener",self._wsl_listener),
            ("loopback_probe",self._listener_probe),
            ("firewall",lambda: self._firewall_comparison(before)),
        )

    def docker(self, *args, payload=None, check=True, timeout=40):
        """Use only the provided dispatcher selected for this disposable run."""
        process = subprocess.run((*self.wsl, "docker", *args), input=payload, timeout=remaining(self.setup_deadline,timeout),
                                 stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8")
        if check and process.returncode:
            diagnostic = process.stderr[-2500:].replace(self.password, "[fixture credential]")
            raise RuntimeError(f"Fixture Docker {args[0]} failed: {diagnostic}")
        return process

    def container_cleanup(self, name):
        """Remove only the named synthetic container and verify it no longer exists."""
        self.docker("rm", "-f", name, check=False, timeout=self.cleanup_budget(40))
        assert self.docker("inspect", name, check=False, timeout=self.cleanup_budget(40)).returncode != 0

    def network_cleanup(self, name):
        """Remove only the named bridge after its synthetic processes are gone."""
        self.docker("network", "rm", name, timeout=self.cleanup_budget(40))
        assert self.docker("network", "inspect", name, check=False, timeout=self.cleanup_budget(40)).returncode != 0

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

    def admin(self, action, data, *, deadline=float('inf')):
        """Mutate/read fixture state via admin services, never direct Runtime endpoints."""
        result = self.docker("exec", "-i", self.backend, "python", "/harness/backend.py", action,
                             payload=json.dumps(data),timeout=remaining(deadline,40))
        return json.loads(result.stdout)

    def capacity_diagnostics(self, *, deadline=float('inf')):
        """Return only bounded structured records emitted by the private test backend."""
        recent = self.docker(
            "exec", self.backend, "python", "-c",
            "from pathlib import Path; p=Path('/state/capacity-failures.json'); "
            "print(p.read_text() if p.is_file() else '[]')",timeout=remaining(deadline,40),
        )
        for record in json.loads(recent.stdout)[-24:]:
            print("fixture-capacity-final-sample "+json.dumps(record),flush=True)
        logs = self.docker("logs",self.backend,timeout=remaining(deadline,40)).stdout.splitlines()
        for name, limit in (("fixture-capacity-sample ",24),("fixture-capacity-counts ",12)):
            selected = [line.removeprefix(name) for line in logs if line.startswith(name)]
            for record in selected[-limit:]:
                print(name+json.dumps(json.loads(record)),flush=True)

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
        print("Fixture identity " + json.dumps({"tag": self.tag, "port": self.port}), flush=True)
        for name, internal in ((self.storage, True), (self.proxy, True), (self.edge, False)):
            self.docker("network", "create", *(("--internal",) if internal else ()), name)
            self.resources.callback(self.network_cleanup, name)
        subprocess.run(self.powershell("create"), check=True, timeout=remaining(self.setup_deadline,20))
        self.docker("run", "--rm", "--pull=never", "--network", "none",
                    *self.mount(self.root, "/fixture", writable=True),
                    *self.env(FIXTURE_SPLIT_CERTIFICATES=str(self.split_certificates)),
                    *self.python("/harness/pki.py"))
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
                    *self.mount(self.root + "/edge/admitted", "/public-fixture-leaves"),
                    *self.env(FIXTURE_SPLIT_CERTIFICATES=str(self.split_certificates)),
                    *self.env(FIXTURE_CAPACITY_DIAGNOSTIC="1" if self.diagnostic_capacity else "0"),
                    *self.env(FIXTURE_G1_FAULTS=("journaled" if self.journaled_client else "1")
                              if getattr(self, "g1_faults", False) else "0"),
                    *self.env(LIGHTHOUSE_DATABASE_URL=self.url("lighthouse_runtime"), LIGHTHOUSE_ENVIRONMENT="test",
                              LIGHTHOUSE_API_HOST="0.0.0.0", LIGHTHOUSE_API_PORT="8000",
                              LIGHTHOUSE_API_CERT_FILE="/tls/server.pem", LIGHTHOUSE_API_KEY_FILE="/tls/server.key",
                              LIGHTHOUSE_OWNER_CONTROL_FILE="/state/control.json", LIGHTHOUSE_RUNTIME_ORIGIN=self.origin,
                              LIGHTHOUSE_MACHINE_CA_FILE="/trust/machine-ca.pem",
                              LIGHTHOUSE_PROXY_LEAF_FILE="/tls/allowed-proxy.pem"),
                    *self.python("/harness/backend.py", "serve-capacity" if self.capacity else "serve"))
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
            self.docker("stop", "-t", "12", self.backend, timeout=self.cleanup_budget(40))
            code = self.docker("inspect", "--format", "{{.State.ExitCode}}", self.backend,
                               timeout=self.cleanup_budget(40)).stdout.strip()
            if code != "0":
                raise RuntimeError(f"Paired backend exited with status {code}")
            print(f"Actual paired backend SIGTERM shutdown {monotonic() - start:.2f}s", flush=True)
        finally:
            self.container_cleanup(self.backend)

    def run_clients(self, targets):
        """Drive both selected transports using only the public Caddy path."""
        from shutil import copyfile
        copyfile(SOURCE / "Transport.cs", self.workspace / "Transport.cs")
        windows = Bridge(self.resources, self.powershell("serve"), deadline=lambda: self.phase_deadline)
        linux = self.tag + "-client"
        self.resources.callback(self.container_cleanup, linux)
        tools = Bridge(self.resources, (*self.wsl, "docker", "run", "--rm", "-i", "--pull=never", "--name", linux,
            "--network", self.edge, *self.mount(self.root + "/edge/ca.pem", "/fixture/edge/ca.pem"),
            *self.mount(self.root + "/edge/admitted/linux.pem", "/fixture/edge/admitted/linux.pem"),
            *self.mount(self.root + "/linux-signing.key", "/fixture/linux-signing.key"),
            *self.mount(self.root + "/linux-machine.key", "/fixture/linux-machine.key"),
            *self.python("/harness/wire_tools.py")), deadline=lambda: self.phase_deadline)
        for platform, transport, spki_file in (
            ("windows", windows, "runtime.spki"), ("linux", tools, "linux.spki"),
        ):
            client = Client(platform, transport, tools, targets[platform],
                            (self.workspace / spki_file).read_bytes(), self.admin)
            if platform == "windows" and self.journaled_client:
                self.check_journaled_client(client)
                continue
            descriptor, secret = client.run()
            if platform == "windows" and self.native_helper:
                self.check_native_helper(client, descriptor, secret)
        logs = self.docker("logs", self.backend)
        assert logs.stdout.count("Fixture withheld committed Session result") == 4
        if self.journaled_client:
            assert logs.stdout.count("Fixture withheld committed heartbeat result") == 1
        print("Verified four post-commit losses: create and replacement per platform", flush=True)


    def check_journaled_client(self, client):
        """Run actual journal-first enrollment and two restart recoveries with fixture-only state."""
        import asyncio
        from shutil import which

        from cryptography import x509
        from cryptography.hazmat.primitives.serialization import Encoding

        from src.backend.domain.errors.runtime_client import RuntimeTransportUnconfirmedError
        from src.backend.domain.runtime_client_attempt import RuntimeAttemptPhase, RuntimeJournalBinding, RuntimeJournalState
        from src.backend.domain.runtime_enrollment import EnrollmentTarget
        from src.backend.infrastructure.adapters.runtime_request_preparation import RuntimeRequestPreparation
        from src.backend.infrastructure.adapters.windows.custody import WindowsMachineChannel
        from src.backend.infrastructure.adapters.windows.runtime_journal import WindowsRuntimeJournal
        from src.backend.services.runtime_client import RuntimeClientEnrollment, RuntimeClientSessions
        from src.backend.services.runtime_heartbeat_client import RuntimeHeartbeatClient
        from tests.test_runtime_heartbeat_client import sample
        from tests.runtime_wire.exercise import CHALLENGE
        from tests.test_windows_runtime_journal import _LOCK_DOWN

        windows_shell = which("pwsh")
        if windows_shell is None:
            raise RuntimeError("Pinned fixture runtime not found")
        shell = Path(windows_shell).resolve()
        root = self.workspace / "journal"
        root.mkdir()
        import os
        subprocess.run((shell, "-NoLogo", "-NoProfile", "-NonInteractive", "-Command", _LOCK_DOWN),
                       env=os.environ | {"LIGHTHOUSE_FIXTURE_DIRECTORY": str(root)}, capture_output=True,
                       check=True, timeout=10, creationflags=subprocess.CREATE_NO_WINDOW)
        selected = {key: UUID(value) for key, value in client.target.items()}
        fingerprint = sha256(client.spki).hexdigest()
        installation = UUID(client.binding["audience"].split(":")[3])
        integration = UUID(self.admin("bind", client.target)["uid"])
        scope = RuntimeJournalBinding(installation, client.binding["authority_epoch"], client.binding["audience"],
                                      EnrollmentTarget(**selected), integration, fingerprint)
        ca = x509.load_pem_x509_certificate((self.workspace / "edge/ca.pem").read_bytes()).public_bytes(Encoding.DER)
        client.get(client.send("/health/ready"))
        client._edge_negatives()
        observation = client.get(client.send(CHALLENGE, {
            "purpose": "certificate_probe", "machine_certificate_uid": client.target["machine_certificate_uid"],
        }))
        assert observation["observed_at"] and observation["fingerprint"] == client.fingerprint
        permit = self.admin("authorize", client.target)

        async def exercise():
            """Use real native ownership and reopen the protected journal after each withheld response."""
            def deadline() -> float:
                return asyncio.get_running_loop().time() + 8

            async def lost(action) -> None:
                try:
                    await action(deadline=deadline())
                except RuntimeTransportUnconfirmedError:
                    return
                raise AssertionError("Fixture did not withhold the committed response")

            async def open_wire():
                return await WindowsMachineChannel.open(
                    shell, origin=self.origin, loopback=True, key_name=self.tag + "-runtime",
                    runtime_digest=fingerprint, machine_digest=client.fingerprint, server_ca_der=ca, deadline=deadline(),
                )

            wire = await open_wire()
            journal = None
            try:
                journal = await WindowsRuntimeJournal.open(shell, root, scope, deadline=deadline())
                await journal.save(RuntimeJournalState(1, 1, scope, RuntimeAttemptPhase.ENROLLMENT_INCOMPLETE),
                                   expected_revision=None, deadline=deadline())
                encoder = RuntimeRequestPreparation(self.origin, wire)

                def sessions():
                    return RuntimeClientSessions(origin=self.origin, scope=scope, machine_fingerprint=client.fingerprint,
                                                journal=journal, transport=wire,
                                                encoder=RuntimeRequestPreparation(self.origin, wire))

                enrollment = RuntimeClientEnrollment(
                    origin=self.origin, scope=scope, machine_fingerprint=client.fingerprint,
                    journal=journal, transport=wire, signer=wire, encoder=encoder,
                )
                await enrollment.start(UUID(permit["uid"]), permit["credential"], deadline=deadline())
                enrolled = await enrollment.complete(deadline=deadline())
                assert enrolled.phase is RuntimeAttemptPhase.ENROLLED
                assert permit["credential"].encode() not in (root / "runtime-journal.dpapi").read_bytes()
                await lost(sessions().create)
                pending = await journal.load(scope, deadline=deadline())
                first = self.admin("observe", {"operation": str(pending.pending_execution.uid)})
                await wire.close(deadline=deadline())
                wire = await open_wire()
                await journal.close(deadline=deadline())
                journal = await WindowsRuntimeJournal.open(shell, root, scope, deadline=deadline())
                recovered = await sessions().recover(deadline=deadline())
                assert recovered.original == await sessions().inspect(deadline=deadline())
                original = recovered.original
                assert str(original.session_uid) == first["uid"]
                proposal = await sessions().prepare_replacement(deadline=deadline())
                assert self.admin("approve", {"operation": str(proposal.proposal_operation_uid),
                                              "proposal": proposal.proposal.model_dump(mode="json")})["approved"]
                await lost(sessions().activate_replacement)
                pending = await journal.load(scope, deadline=deadline())
                second = self.admin("observe", {"operation": str(pending.pending_execution.uid)})
                await wire.close(deadline=deadline())
                wire = await open_wire()
                await journal.close(deadline=deadline())
                journal = await WindowsRuntimeJournal.open(shell, root, scope, deadline=deadline())
                newer = await sessions().recover(deadline=deadline())
                assert newer.original == await sessions().inspect(deadline=deadline())
                assert str(newer.original.session_uid) == second["uid"]
                assert newer.original.session_uid != original.session_uid
                assert newer.original.fence_counter == original.fence_counter + 1
                def heartbeat():
                    return RuntimeHeartbeatClient(
                        scope=scope, origin=self.origin, machine_fingerprint=client.fingerprint,
                        journal=journal, transport=wire, encoder=RuntimeRequestPreparation(self.origin, wire),
                    )
                try:
                    await heartbeat().pulse(sample(1), deadline=deadline())
                except RuntimeTransportUnconfirmedError:
                    pass
                else:
                    raise AssertionError("Fixture did not withhold the committed heartbeat")
                await wire.close(deadline=deadline())
                wire = await open_wire()
                await journal.close(deadline=deadline())
                journal = await WindowsRuntimeJournal.open(shell, root, scope, deadline=deadline())
                renewed = await heartbeat().recover(deadline=deadline())
                assert renewed.heartbeat_sequence == 1 and renewed.last_closed_intent_number == 1
                assert renewed.original == newer.original and renewed.current_lease_expires_at > newer.original.original_lease_expires_at
                assert await sessions().inspect(deadline=deadline()) == newer.original
                print("Windows protected client: bound enrollment, two Session recoveries and one signed heartbeat recovery", flush=True)
            finally:
                if journal is not None:
                    await journal.close(deadline=deadline())
                await wire.close(deadline=deadline())

        asyncio.run(exercise())

    def check_native_helper(self, client, descriptor, secret):
        """Run a fresh signed current read through the pinned CNG/Schannel helper."""
        import asyncio
        from shutil import which

        from cryptography import x509
        from cryptography.hazmat.primitives.serialization import Encoding

        from src.backend.domain.errors.runtime_client import RuntimeTransportUnconfirmedError
        from src.backend.infrastructure.adapters.runtime_request_preparation import RuntimeRequestPreparation
        from src.backend.infrastructure.adapters.windows.custody import WindowsMachineChannel
        from src.backend.services.contracts.runtime_client import PreparedRuntimeRequest
        from tests.runtime_wire.exercise import CHALLENGE, INSPECT, token

        async def verify():
            """Use only preexisting fixture identities and a fresh nonrenewing read."""
            trusted = x509.load_pem_x509_certificate((self.workspace / "edge/ca.pem").read_bytes())
            incorrect = x509.load_pem_x509_certificate((self.workspace / "edge/backend-ca.pem").read_bytes())
            executable = which("pwsh")
            if executable is None:
                raise RuntimeError("Pinned test shell unavailable")
            shell = Path(executable).resolve()
            deadline = lambda: asyncio.get_running_loop().time() + 6
            kwargs = dict(origin=self.origin, loopback=True, key_name=self.tag + "-runtime",
                          runtime_digest=sha256(client.spki).hexdigest(), machine_digest=client.fingerprint)
            intent = {**client.binding, "purpose": "session_inspect", "operation_uid": descriptor["operation_uid"],
                      "execution_verifier": token(sha256(secret).digest()), "session_uid": descriptor["uid"]}
            challenge_request = PreparedRuntimeRequest(
                "POST", self.origin + CHALLENGE, json.dumps(intent, separators=(",", ":")).encode(),
                (("Content-Type", "application/json"),),
            )

            wrong = await WindowsMachineChannel.open(shell, **kwargs, server_ca_der=incorrect.public_bytes(Encoding.DER),
                                                     deadline=deadline())
            try:
                try:
                    await wrong.send(challenge_request, deadline=deadline())
                except RuntimeTransportUnconfirmedError:
                    pass
                else:
                    raise AssertionError("Native helper accepted the untrusted server CA")
            finally:
                await wrong.close(deadline=deadline())

            wire = await WindowsMachineChannel.open(shell, **kwargs, server_ca_der=trusted.public_bytes(Encoding.DER),
                                                    deadline=deadline())
            try:
                assert (await wire.public_key(deadline=deadline())).spki == client.spki
                received = await wire.send(challenge_request, deadline=deadline())
                assert received.status == 200, received.status
                challenge = json.loads(received.body)
                assert challenge["purpose"] == "session_inspect" and challenge["result_session_uid"] == descriptor["uid"]
                assert challenge["authentication_key_uid"] == client.binding["authentication_key_uid"]
                assert challenge["audience"] == client.binding["audience"]
                assert challenge["result_fence"] == descriptor["fence"]
                request = {
                    **client.binding, "purpose": "session_inspect", "operation_uid": descriptor["operation_uid"],
                    "challenge_uid": challenge["challenge_uid"], "session_uid": descriptor["uid"],
                    "session_fence": challenge["result_fence"],
                }
                codec = RuntimeRequestPreparation(self.origin, wire)
                prepared = await codec.prepare(
                    path=INSPECT, body=json.dumps(request, separators=(",", ":")).encode(),
                    runtime_uid=client.binding["runtime_uid"], machine_fingerprint=client.fingerprint,
                    key_id=client.binding["authentication_key_uid"], nonce=challenge["nonce"],
                    issued_at=challenge["issued_at"], expires_at=challenge["expires_at"],
                    execution_secret=secret, deadline=deadline(),
                )
                result = await wire.send(prepared, deadline=deadline())
                assert result.status == 200, result.status
                reply = json.loads(result.body)
                assert reply["current"] and reply["session"] == descriptor
            finally:
                await wire.close(deadline=deadline())
            print("Pinned native helper: CNG SPKI/signature, Schannel Caddy inspection, untrusted CA denied", flush=True)

        asyncio.run(verify())


def main():
    """Require explicit disposable execution; no live default bindings."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--distribution", required=True)
    parser.add_argument("--python-image", required=True)
    parser.add_argument("--deps", type=Path, help="Optional directory of pinned Linux fixture-only dependencies")
    parser.add_argument("--native-helper", action="store_true", help="Check packaged Pass 4 helper in fixture only")
    parser.add_argument("--journaled-client", action="store_true", help="Use the protected Pass 4 Windows client in the fixture")
    parser.add_argument("--capacity",type=int,choices=(1,5,10,25,50,100),help="Warm a disposable all-shared capacity cell")
    parser.add_argument("--capacity-seconds",type=int,choices=(10,60,120,900),default=10)
    parser.add_argument("--capacity-certificates", choices=("shared","separate"), default="shared")
    parser.add_argument("--capacity-starts", choices=("synchronized","phased"), default="synchronized")
    parser.add_argument("--capacity-reuse-tls", action="store_true",
                        help="Reuse one verified TLS connection per synthetic Runtime when available")
    parser.add_argument("--capacity-diagnostic",action="store_true",
                        help="Enable bounded sanitized backend traces for approved 100-Runtime cells")
    args = parser.parse_args()
    if args.capacity_diagnostic and (args.capacity != 100 or args.capacity_seconds not in (120,900)):
        parser.error("Diagnostic tracing requires a 100-Runtime, 120- or 900-second fixture")
    if args.capacity and (args.native_helper or args.journaled_client):
        parser.error("Use separate disposable runs for capacity and the native/journal proof")
    if not args.capacity and (args.capacity_certificates != "shared" or args.capacity_starts != "synchronized"
                              or args.capacity_reuse_tls):
        parser.error("Capacity topology and start timing require --capacity")
    if args.deps is not None and not args.deps.is_dir():
        parser.error("Pinned fixture dependency directory is absent")
    before = firewall_scope()
    if args.capacity:
        run_bounded_capacity(args, before)
        return
    try:
        with TemporaryDirectory(prefix="lhwire-") as directory, ExitStack() as resources:
            stack = Stack(resources, Path(directory), args)
            prepare_stack(stack)
            targets = stack.start()
            stack.run_clients(targets)
        print("PASS: named Docker fixtures, TLS files and Windows keys removed", flush=True)
    finally:
        assert firewall_scope() == before, "Windows firewall/source scope changed during fixture"
        print("Windows firewall/source scope unchanged", flush=True)


def prepare_stack(stack, *, register_windows_cleanup=True):
    """Register exact Windows cleanup before the first key is created."""
    mode = subprocess.check_output((*stack.wsl, "wslinfo", "--networking-mode"),
                                   text=True, timeout=remaining(stack.setup_deadline, 10)).strip()
    if mode != "mirrored":
        raise RuntimeError("KEVEN proof requires existing WSL mirrored networking")
    print("WSL mode:", mode, flush=True)
    if register_windows_cleanup:
        stack.resources.callback(stack.cleanup_windows)
    stack.initialize()


def run_bounded_capacity(args, before, *, exercise=None):
    """Own the load and its single verified teardown, including failure paths."""
    from tests.runtime_wire.capacity import capacity

    directory = TemporaryDirectory(prefix="lhwire-",delete=False)
    root = Path(directory.name).resolve(strict=True)
    if root.parent != Path(directory.name).parent.resolve(strict=True) or not root.name.startswith("lhwire-"):
        raise RuntimeError("Unexpected disposable workspace location")
    resources = ExitStack()
    stack = vm_hold = failure = None
    windows_attempted = False
    try:
        stack = Stack(resources, root, args)
        stack.g1_faults = exercise is not None
        vm_hold = stack.hold_fixture_vm(args.capacity_seconds, register=False)
        fixture_boot = stack.await_fixture_vm(vm_hold)
        stack.translate_paths(args.deps)
        windows_attempted = True
        prepare_stack(stack,register_windows_cleanup=False)
        targets = stack.start()
        if exercise is None:
            capacity(stack, targets, args.capacity, args.capacity_seconds, vm_hold, fixture_boot,
                     phased=args.capacity_starts == "phased", reuse=args.capacity_reuse_tls,
                     diagnostic=args.capacity_diagnostic)
        else:
            started = monotonic()
            stack.measurement_limits(started, started + 180)
            exercise(stack, targets, started + 180)
            if stack.check_fixture_vm(vm_hold, deadline=stack.phase_deadline) != fixture_boot:
                raise RuntimeError("Disposable WSL boot changed during acceptance")
    except BaseException as error:
        failure = error
        raise
    finally:
        deadline = min(monotonic(), stack.phase_deadline if stack is not None else float("inf")) + CLEANUP_SECONDS
        if stack is not None:
            stack.cleanup_deadline = deadline
            stack.setup_deadline = float("inf")

        def completed(action,*params):
            action(*params)
            return "verified"

        def remove_workspace():
            if not root.exists():
                return "absent"
            if root.resolve(strict=True) != root or root.is_symlink():
                return "unconfirmed_target"
            directory.cleanup()
            return "present" if root.exists() else "absent"

        def report(name, result):
            print("fixture-cleanup " + json.dumps({"check":name,"result":result}),flush=True)

        steps = [("fixture_stop",lambda: completed(resources.close))]
        if stack is not None and windows_attempted:
            steps.extend(stack.teardown_checks(before))
            if stack.port is not None:
                steps.append(("windows_cng_and_leaves",lambda: completed(stack.cleanup_windows)))
            else:
                steps.append(("windows_cng_and_leaves",lambda: "not_allocated"))
        else:
            steps.extend((name, lambda: "not_allocated") for name in (
                "docker_containers", "docker_networks", "windows_listener", "wsl_listener",
                "loopback_probe", "windows_cng_and_leaves",
            ))
            if stack is not None:
                steps.append(("firewall", lambda: stack._firewall_comparison(before)))
            else:
                steps.append(("firewall",lambda: "matched" if before is not None and
                              firewall_scope(timeout=remaining(deadline,15))==before else "unconfirmed_check"))
        if vm_hold is not None:
            steps.append(("wsl_fixture_hold",lambda: completed(stack.close_fixture_vm_hold,vm_hold)))
        steps.append(("tls_workspace",remove_workspace))

        def teardown():
            results = check_cleanup_steps(steps,deadline,report)
            okay = {"verified","absent","matched","not_allocated"}
            if any(status not in (okay|{"refused","indeterminate"} if name=="loopback_probe" else okay)
                   for name,status in results.items()):
                raise RuntimeError("One or more exact teardown checks failed")

        try:
            bounded_cleanup(teardown,deadline)
        except Exception as cleanup_error:
            print("Fixture cleanup unconfirmed; do not run another cell",flush=True)
            if failure is None:
                raise
            failure.add_note(f"Independent fixture cleanup remained unconfirmed ({type(cleanup_error).__name__})")
        else:
            print("PASS: exact fixture containers, networks, listener, TLS workspace and Windows keys removed",flush=True)


if __name__ == "__main__":
    main()
