"""Exercise the enrollment wire boundary and four real PostgreSQL principals."""

from datetime import UTC, datetime, timedelta
import os
import secrets
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from uuid import UUID, uuid4

from alembic import command
from alembic.config import Config
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID
import psycopg
from psycopg import sql
from sqlalchemy import create_engine
from sqlalchemy.engine import make_url

from tests.postgres_fixtures import ROOT


class RegistryEnrollmentTests(unittest.TestCase):
    """Use an explicitly disposable PG17 cluster; never use an ordinary database."""

    def test_grants_enrollment_replacement_restart_and_backfill(self):
        configured = os.getenv("LIGHTHOUSE_TEST_REGISTRY_ADMIN_URL")
        if not configured:
            self.skipTest("Set LIGHTHOUSE_TEST_REGISTRY_ADMIN_URL to a disposable, empty PG17 cluster")
        url = make_url(configured)
        self.assertEqual(url.username, "lighthouse_admin")
        self.assertEqual(url.host, "127.0.0.1")
        self.assertEqual(url.database, "postgres")
        roles = ("lighthouse_backend", "lighthouse_node", "lighthouse_migrate")
        database_name = "lighthouse_registry_" + uuid4().hex
        passwords = {role: secrets.token_hex(24) for role in roles}

        def connect(role, database=database_name):
            return psycopg.connect(host=url.host, port=url.port, dbname=database,
                user=role, password=url.password if role == url.username else passwords[role],
                connect_timeout=5, autocommit=True)

        with connect(url.username, "postgres") as admin:
            self.assertEqual(admin.info.server_version // 10000, 17)
            self.assertTrue(admin.execute("SELECT rolsuper FROM pg_roles WHERE rolname = current_user").fetchone()[0])
            self.assertFalse(admin.execute(
                "SELECT 1 FROM pg_roles WHERE rolname = ANY(%s)", (list(roles),)).fetchall(),
                "Expected an isolated cluster without pre-existing application roles")
            admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(database_name)))
            created = []
            try:
                for role, password in passwords.items():
                    admin.execute(sql.SQL(
                        "CREATE ROLE {} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION PASSWORD {}"
                    ).format(sql.Identifier(role), sql.Literal(password)))
                    created.append(role)
                admin.execute(sql.SQL("REVOKE ALL ON DATABASE {} FROM PUBLIC").format(sql.Identifier(database_name)))
                for role in roles:
                    admin.execute(sql.SQL("GRANT CONNECT ON DATABASE {} TO {}")
                                  .format(sql.Identifier(database_name), sql.Identifier(role)))
                with connect(url.username) as provision:
                    provision.execute("REVOKE ALL ON SCHEMA public FROM PUBLIC")
                    provision.execute("GRANT USAGE, CREATE ON SCHEMA public TO lighthouse_migrate")
                    provision.execute("GRANT USAGE ON SCHEMA public TO lighthouse_backend, lighthouse_node")
                self._exercise(url, database_name, passwords, connect)
            finally:
                admin.execute(sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(database_name)))
                for role in reversed(created):
                    admin.execute(sql.SQL("DROP ROLE {}").format(sql.Identifier(role)))

    def _exercise(self, url, database_name, passwords, connect):
        """Backfill an existing Project and verify grants, restart and real TLS."""
        import grpc
        from lighthouse.backend.registry.v1 import registry_pb2 as registry
        from lighthouse.backend.registry.v1 import registry_pb2_grpc
        from lighthouse.backend.runtime_credentials.v1 import runtime_credentials_pb2 as keys
        from lighthouse.backend.runtime_credentials.v1 import runtime_credentials_pb2_grpc
        from src.backend.infrastructure.database.sqlalchemy.session import Database
        from src.backend.services.api.native_grpc import enrollment_server

        migration = create_engine(url.set(database=database_name, username="lighthouse_migrate",
                                          password=passwords["lighthouse_migrate"]))
        project_uid, account_uid = uuid4(), uuid4()
        try:
            with migration.begin() as connection:
                config = Config(str(ROOT / "alembic.ini"))
                config.attributes["connection"] = connection
                command.upgrade(config, "20261130_02")
            with connect("lighthouse_migrate") as schema_owner:
                schema_owner.execute("""
                    INSERT INTO repo_accounts (uid, github_id, login, account_type, label)
                    VALUES (%s, 1, 'fixture', 'user', '')
                """, (account_uid,))
                schema_owner.execute("""
                    INSERT INTO projects (uid, repo_account_uid, github_repository_id, github_repository, name, description)
                    VALUES (%s, %s, 2, 'fixture/repo', 'Project', '')
                """, (project_uid, account_uid))
            with migration.begin() as connection:
                config.attributes["connection"] = connection
                command.upgrade(config, "head")
            backend_url = url.set(database=database_name, username="lighthouse_backend",
                                  password=passwords["lighthouse_backend"])
            backend = Database(backend_url)
            self.addCleanup(backend.dispose)
            with backend.open() as repos, repos.transactions.transaction(read_only=True):
                restored = repos.projects.get(project_uid)
                self.assertEqual((restored.state.value, restored.repo_account_uid, restored.github_repository_id),
                                 ("ACTIVE", account_uid, 2))

            certificate, tls_key = _certificate()
            token = secrets.token_urlsafe(32)
            metadata = (("authorization", "Bearer " + token),)
            deadline = 8
            with enrollment_server(backend, "127.0.0.1:0", certificate=certificate,
                                   private_key=tls_key, token=token.encode()) as port, grpc.secure_channel(
                f"localhost:{port}", grpc.ssl_channel_credentials(root_certificates=certificate),
            ) as channel:
                reg = registry_pb2_grpc.RegistryServiceStub(channel)
                credential = runtime_credentials_pb2_grpc.RuntimeCredentialServiceStub(channel)
                with self.assertRaises(grpc.RpcError) as unauthorized:
                    reg.InitializeLocalInstallation(registry.InitializeLocalInstallationRequest(machine_name="denied"),
                                                    timeout=deadline)
                self.assertEqual(unauthorized.exception.code(), grpc.StatusCode.UNAUTHENTICATED)
                self.assertFalse(reg.GetRegistry(registry.GetRegistryRequest(), metadata=metadata,
                                                 timeout=deadline).snapshot.HasField("installation"))
                local = reg.InitializeLocalInstallation(registry.InitializeLocalInstallationRequest(machine_name="KEVEN synthetic"),
                                                        metadata=metadata, timeout=deadline).snapshot.installation
                agent = reg.RegisterAgent(registry.RegisterAgentRequest(name="fixture"), metadata=metadata,
                                          timeout=deadline).snapshot.agents[0]
                first = reg.RegisterRuntime(registry.RegisterRuntimeRequest(agent_uid=agent.uid, name="one", integration_key="codex"),
                                            metadata=metadata, timeout=deadline).snapshot.runtimes[0]
                runtimes = reg.RegisterRuntime(registry.RegisterRuntimeRequest(agent_uid=agent.uid, name="two", integration_key="codex"),
                                               metadata=metadata, timeout=deadline).snapshot.runtimes
                second = next(runtime for runtime in runtimes if runtime.uid != first.uid)
                issuance = credential.IssueCredential(keys.IssueCredentialRequest(runtime_uid=first.uid),
                                                       metadata=metadata, timeout=deadline)
                for value in (local.machine.uid, local.node.uid, agent.uid, first.uid, second.uid,
                              issuance.summary.credential_uid):
                    self.assertEqual((str(UUID(value)), UUID(value).version), (value, 7))
                self.assertEqual((first.agent_uid, first.node_uid), (agent.uid, local.node.uid))
                redemption = keys.RedeemCredentialRequest(runtime_uid=first.uid, credential_uid=issuance.summary.credential_uid,
                                                          download_handle=issuance.download_handle)
                result = credential.RedeemCredential(redemption, metadata=metadata, timeout=deadline)
                self.assertEqual(result.filename, f"{first.uid}.pem")
                self.assertIsNotNone(serialization.load_pem_private_key(result.private_key_pem, password=None))
                with self.assertRaises(grpc.RpcError) as replay:
                    credential.RedeemCredential(redemption, metadata=metadata, timeout=deadline)
                self.assertEqual(replay.exception.code(), grpc.StatusCode.FAILED_PRECONDITION)
                confirmed = credential.ConfirmCredentialSaved(keys.ConfirmCredentialSavedRequest(
                    runtime_uid=first.uid, credential_uid=issuance.summary.credential_uid),
                    metadata=metadata, timeout=deadline).summary
                self.assertTrue(confirmed.HasField("saved_datetime"))
                self.assertEqual(confirmed.possession, keys.POSSESSION_STATE_UNKNOWN)
                replacement = credential.IssueCredential(keys.IssueCredentialRequest(runtime_uid=first.uid),
                                                         metadata=metadata, timeout=deadline)
                self.assertEqual(replacement.summary.runtime_uid, first.uid)
                self.assertNotEqual(replacement.summary.credential_uid, issuance.summary.credential_uid)
                if executable := os.getenv("LIGHTHOUSE_TEST_NATIVE_ENROLLMENT_EXE"):
                    _run_native(executable, port, certificate, token, second.uid)
                    native_summary = credential.GetSummary(keys.GetSummaryRequest(runtime_uid=second.uid),
                                                           metadata=metadata, timeout=deadline).summary
                    self.assertTrue(native_summary.HasField("saved_datetime"))
                    self.assertEqual(native_summary.possession, keys.POSSESSION_STATE_UNKNOWN)

            backend.dispose()
            restarted = Database(backend_url)
            self.addCleanup(restarted.dispose)
            with enrollment_server(restarted, "127.0.0.1:0", certificate=certificate,
                                   private_key=tls_key, token=token.encode()) as port, grpc.secure_channel(
                f"localhost:{port}", grpc.ssl_channel_credentials(root_certificates=certificate),
            ) as channel:
                snapshot = registry_pb2_grpc.RegistryServiceStub(channel).GetRegistry(
                    registry.GetRegistryRequest(), metadata=metadata, timeout=deadline).snapshot
                self.assertEqual(snapshot.installation.node.uid, local.node.uid)
                self.assertEqual({runtime.uid for runtime in snapshot.runtimes}, {first.uid, second.uid})
                self.assertEqual(next(r for r in snapshot.runtimes if r.uid == first.uid).credential_ref,
                                 replacement.summary.credential_uid)
                with self.assertRaises(grpc.RpcError) as lost:
                    runtime_credentials_pb2_grpc.RuntimeCredentialServiceStub(channel).RedeemCredential(
                        keys.RedeemCredentialRequest(runtime_uid=first.uid, credential_uid=replacement.summary.credential_uid,
                                                     download_handle=replacement.download_handle),
                        metadata=metadata, timeout=deadline)
                self.assertEqual(lost.exception.code(), grpc.StatusCode.FAILED_PRECONDITION)
            restarted.dispose()

            with connect("lighthouse_backend") as application, connect("lighthouse_node") as node:
                self.assertEqual(node.execute("SELECT count(*) FROM agent_runtimes").fetchone()[0], 2)
                self.assertEqual(node.execute("UPDATE runtime_credentials SET last_proven_datetime=now()").rowcount,
                                 3 if os.getenv("LIGHTHOUSE_TEST_NATIVE_ENROLLMENT_EXE") else 2)
                self.assertEqual(node.execute("UPDATE nodes SET desired_mode='SUSPENDED'").rowcount, 1)
                for db, denied in (
                    (application, "UPDATE runtime_credentials SET last_proven_datetime=now()"),
                    (application, "UPDATE nodes SET desired_mode='SUSPENDED'"),
                    (node, "UPDATE agent_runtimes SET lifecycle='RETIRED'"),
                    (node, "UPDATE projects SET state='INACTIVE'"),
                    (node, "UPDATE runtime_credentials SET revoked_datetime=now()"),
                ):
                    with self.assertRaises(psycopg.errors.InsufficientPrivilege):
                        db.execute(denied)
                for db in (application, node):
                    for denied in ("CREATE TABLE public.not_allowed (x integer)",
                                   "UPDATE administrative_audits SET detail='not allowed'",
                                   "DELETE FROM administrative_audits"):
                        with self.assertRaises(psycopg.errors.InsufficientPrivilege):
                            db.execute(denied)
                with self.assertRaises(psycopg.errors.ForeignKeyViolation):
                    application.execute("UPDATE agent_runtimes SET credential_ref=%s WHERE uid=%s",
                                        (replacement.summary.credential_uid, second.uid))
            with connect(url.username) as admin:
                entries = admin.execute("SELECT action, uid FROM administrative_audits").fetchall()
                self.assertTrue(all(uid.version == 7 for _, uid in entries))
                self.assertEqual(admin.execute(
                    "SELECT agent_uid, node_uid, credential_ref FROM agent_runtimes WHERE uid = %s",
                    (UUID(first.uid),),
                ).fetchone(), (UUID(agent.uid), UUID(local.node.uid), UUID(replacement.summary.credential_uid)))
                expected = [
                    "installation.register", "agent.register", "runtime.register", "runtime.register",
                    "runtime.credential.issue", "runtime.credential.save_confirmed", "runtime.credential.replace",
                ]
                if os.getenv("LIGHTHOUSE_TEST_NATIVE_ENROLLMENT_EXE"):
                    expected += ["runtime.credential.issue", "runtime.credential.save_confirmed"]
                self.assertCountEqual([row[0] for row in entries], expected)
            self._exercise_communication_grants(url, database_name, passwords, connect, project_uid, first.uid)
            # Simulate the prior schema retaining a suspended Runtime with no change timestamp.
            with migration.begin() as connection:
                config.attributes["connection"] = connection
                command.downgrade(config, "20261206_02")
            with connect("lighthouse_migrate") as schema_owner:
                schema_owner.execute("UPDATE agent_runtimes SET lifecycle='SUSPENDED' WHERE uid=%s", (second.uid,))
            with migration.begin() as connection:
                config.attributes["connection"] = connection
                command.upgrade(config, "head")
            with connect("lighthouse_node") as node_sql:
                mode, stamp = node_sql.execute(
                    "SELECT lifecycle, lifecycle_changed_datetime FROM agent_runtimes WHERE uid=%s", (second.uid,),
                ).fetchone()
                self.assertEqual(mode, "SUSPENDED")
                self.assertIsNotNone(stamp)
                self.assertIsNone(node_sql.execute(
                    "SELECT lifecycle_changed_datetime FROM agent_runtimes WHERE uid=%s", (first.uid,),
                ).fetchone()[0])
        finally:
            migration.dispose()


    def _exercise_communication_grants(self, url, database_name, passwords, connect, project_uid, runtime_uid):
        """Verify the state-only read and the actual Backend/Node split for the journal."""
        from uuid import UUID
        from src.backend.domain.administration import OwnerAuthority
        from src.backend.domain.errors.registry import RegistryConflictError
        from src.backend.domain.message import Envelope, Message, MessageStatus, Participant, ParticipantKind
        from src.backend.domain.project import ProjectState
        from src.backend.infrastructure.database.sqlalchemy.session import Database
        from src.backend.services.models.project_participation import ProjectRoleCreate, RoleAssignmentCreate
        from src.backend.services.project_participation_service import ProjectParticipationService

        def database(role):
            """Build the real restricted application database connection."""
            result = Database(url.set(database=database_name, username=role, password=passwords[role]))
            self.addCleanup(result.dispose)
            return result

        backend, node = database("lighthouse_backend"), database("lighthouse_node")
        owner = OwnerAuthority()
        with backend.open() as scope:
            service = ProjectParticipationService(scope.participation, scope.transactions, scope.audit)
            role = service.create_role(ProjectRoleCreate(project_uid=project_uid, name="Lead"), owner=owner)
            other = service.create_role(ProjectRoleCreate(project_uid=project_uid, name="Peer"), owner=owner)
            assignment = service.assign(RoleAssignmentCreate(
                project_role_uid=role.uid, runtime_uid=UUID(runtime_uid),
            ), owner=owner)
            with self.assertRaises(RegistryConflictError):
                service.assign(RoleAssignmentCreate(project_role_uid=other.uid, runtime_uid=UUID(runtime_uid)), owner=owner)
        now = datetime.now(UTC)
        message = Message(uuid4(), project_uid, Participant(ParticipantKind.OWNER),
                          Participant(ParticipantKind.PROJECT_ROLE, role.uid), "synthetic", now)
        with node.open() as scope:
            with scope.transactions.transaction():
                self.assertEqual(scope.participation.get_project_state(project_uid), ProjectState.ACTIVE)
                self.assertIsNone(scope.participation.get_project_state(uuid4()))
                self.assertEqual(scope.participation.get_role_assignment(role.uid), assignment)
                scope.communications.accept(Envelope(message, MessageStatus.PENDING, now), None)
            with scope.transactions.transaction():
                persisted = scope.communications.get(message.uid, for_update=True).envelope
                persisted.mark_delivered(now)
                scope.communications.save_envelope(persisted)
        with connect("lighthouse_node") as node_sql, connect("lighthouse_backend") as backend_sql:
            for db, forbidden in (
                (node_sql, "SELECT github_repository FROM projects"),
                (node_sql, "SELECT uid FROM projects FOR UPDATE"),
                (node_sql, "UPDATE messages SET content='forbidden'"),
                (node_sql, "UPDATE project_roles SET name='forbidden'"),
                (node_sql, "UPDATE role_assignments SET released_datetime=now()"),
                (backend_sql, "SELECT uid FROM project_roles FOR UPDATE"),
                (backend_sql, "DELETE FROM projects"),
                (backend_sql, "UPDATE role_assignments SET runtime_uid=runtime_uid"),
                (backend_sql, "SELECT uid FROM messages"),
                (backend_sql, "UPDATE messages SET status='PENDING'"),
            ):
                with self.assertRaises(psycopg.errors.InsufficientPrivilege):
                    db.execute(forbidden)
        with backend.open() as scope:
            service = ProjectParticipationService(scope.participation, scope.transactions, scope.audit)
            released = service.release(assignment.uid, owner=owner)
            self.assertIsNotNone(released.released_datetime)
            self.assertEqual(service.release(assignment.uid, owner=owner), released)
        with node.open() as scope, scope.transactions.transaction(read_only=True):
            self.assertEqual(scope.participation.get_assignment(assignment.uid), released)
            self.assertIsNone(scope.participation.get_role_assignment(role.uid))
        from src.backend.services.project_service import ProjectService

        class RefuseAudit:
            """Inject one deliberate audit failure into the real SQL transaction."""

            def append(self, record):
                """Fail after the Service has staged the lifecycle change."""
                raise RuntimeError("synthetic audit failure")

        with backend.open() as scope:
            service = ProjectService(scope.projects, scope.transactions, RefuseAudit())
            with self.assertRaisesRegex(RuntimeError, "synthetic audit failure"):
                service.delete(project_uid, owner=owner)
        backend.dispose()
        reopened = database("lighthouse_backend")
        with reopened.open() as scope, scope.transactions.transaction(read_only=True):
            self.assertEqual(scope.projects.get(project_uid).state, ProjectState.ACTIVE)
            self.assertEqual(scope.participation.get_assignment(assignment.uid), released)
        reopened.dispose()
        node.dispose()


def _run_native(executable, port, certificate, token, runtime_uid):
    """Execute the same Rust save path with an isolated destination and TLS trust."""
    with TemporaryDirectory(prefix="lighthouse-native-enrollment-") as directory:
        target = Path(directory)
        trust = target / "test-trust.crt"
        trust.write_bytes(certificate)
        secret = target / "synthetic-token"
        secret.write_text(token, encoding="ascii")
        subprocess.run([executable, "--ignored", "--exact", "native_enrollment::tests::native_round_trip"],
                       env=os.environ | {
                           "LIGHTHOUSE_TEST_NATIVE_RUNTIME_UID": runtime_uid,
                           "LIGHTHOUSE_TEST_NATIVE_DESTINATION": directory,
                           "LIGHTHOUSE_ENROLLMENT_PORT": str(port),
                           "LIGHTHOUSE_ENROLLMENT_CA_FILE": str(trust),
                           "LIGHTHOUSE_ENROLLMENT_TOKEN_FILE": str(secret),
                       }, check=True, timeout=40)
        key = target / f"{runtime_uid}.pem"
        if not key.is_file():
            raise AssertionError("Native command did not save the synthetic key")
        key.unlink()


def _certificate():
    """Create a short-lived synthetic TLS identity, without storing the key."""
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "localhost")])
    now = datetime.now(UTC)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(now - timedelta(minutes=2)).not_valid_after(now + timedelta(minutes=15))
            .add_extension(x509.SubjectAlternativeName([x509.DNSName("localhost")]), critical=False)
            .sign(key, hashes.SHA256()))
    return cert.public_bytes(serialization.Encoding.PEM), key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
