"""Exercise the real native desktop listener with synthetic workflow dependencies."""

from collections.abc import Iterator
from contextlib import contextmanager
from threading import Event
from types import SimpleNamespace
import unittest

import grpc
from lighthouse.backend.communications.v1 import communications_pb2 as communication
from lighthouse.backend.communications.v1.communications_pb2_grpc import CommunicationsServiceStub
from lighthouse.backend.github_authorization.v1 import github_authorization_pb2 as github
from lighthouse.backend.github_authorization.v1.github_authorization_pb2_grpc import GithubAuthorizationServiceStub
from lighthouse.backend.projects.v1 import projects_pb2 as projects
from lighthouse.backend.projects.v1.projects_pb2_grpc import ProjectServiceStub

from src.backend.domain.project import Project, ProjectState
from src.backend.services.api.native_grpc import enrollment_server
from tests.test_registry_enrollment_pg import _certificate
from uuid import UUID, uuid4


class _Reads:
    """Supply only synthetic worker-local read data, not deployed storage evidence."""

    def __init__(self):
        self.rows = tuple(Project(uid=uuid4(), repo_account_uid=uuid4(), github_repository_id=9007199254740993 + i,
                                  github_repository="test/repo", name="Test", description="", state=state)
                          for i, state in enumerate((ProjectState.ACTIVE, ProjectState.INACTIVE)))

    @contextmanager
    def transaction(self, *, read_only=False):
        """Track the storage scope of the real ProjectService."""
        yield

    def list(self):
        """Return both states so the real service applies the requested filter."""
        return self.rows

    def get(self, uid):
        """Resolve the retained synthetic Project regardless of lifecycle."""
        return next((row for row in self.rows if row.uid == uid), None)

    @contextmanager
    def open(self):
        """Supply the narrow repositories consumed in this fixture."""
        yield SimpleNamespace(projects=self, accounts=None, transactions=self)


class _IdleWatch:
    """Hold the existing native streaming handler without starting Node."""

    def __init__(self):
        self.entered = Event()
        self.release = Event()

    def watch(self, _context, _request) -> Iterator[object]:
        """Occupy the actual native watch worker until explicitly released."""
        self.entered.set()
        self.release.wait(8)
        yield from ()


def _snapshot(attempt, status="pending"):
    """Return the public shape of existing authorization snapshots."""
    return {"attempt_id": attempt, "status": status, "message": status,
            "expires_in": 12, "next_poll_in": 1, "can_save": False, "user_code": None,
            "verification_uri": None, "authorized_user": None,
            "installation_url": "https://github.com/apps/fixture/installations/new"}


class DesktopWireTests(unittest.TestCase):
    """Test specific composition and transport properties without provider calls."""

    @contextmanager
    def connect(self, *, database=None, workflow=None, watch=None):
        """Open a bounded authenticated synthetic TLS listener."""
        certificate, key = _certificate()
        token = b"synthetic-owner-credential-for-desktop-wire"
        with enrollment_server(database, "127.0.0.1:0", certificate=certificate, private_key=key,
                               token=token, node_owner=watch, desktop_workflow=workflow) as port:
            with grpc.secure_channel(f"localhost:{port}", grpc.ssl_channel_credentials(root_certificates=certificate)) as channel:
                yield channel, (("authorization", "Bearer " + token.decode("ascii")),)

    def test_owner_gate_state_presence_and_exact_ids(self):
        database = _Reads()
        with self.connect(database=database, workflow=object()) as (channel, metadata):
            client = ProjectServiceStub(channel)
            with self.assertRaises(grpc.RpcError) as rejected:
                client.ListProjects(projects.ListProjectsRequest(), timeout=2)
            self.assertEqual(rejected.exception.code(), grpc.StatusCode.UNAUTHENTICATED)
            self.assertEqual(dict(rejected.exception.trailing_metadata())["lighthouse-outcome-unknown"], "false")
            active = client.ListProjects(projects.ListProjectsRequest(state=0), metadata=metadata, timeout=2)
            self.assertEqual([row.github_repository_id for row in active.projects], [9007199254740993])
            self.assertTrue(active.projects[0].HasField("state"))
            all_rows = client.ListProjects(projects.ListProjectsRequest(), metadata=metadata, timeout=2)
            self.assertEqual([row.state for row in all_rows.projects], [0, 1])
            inactive = client.GetProject(projects.GetProjectRequest(project_uid=str(database.rows[1].uid)),
                                         metadata=metadata, timeout=2)
            self.assertEqual(inactive.project.state, 1)
            self.assertEqual(UUID(inactive.project.uid), database.rows[1].uid)
            for value, status, code in (
                ("not-a-uuid", grpc.StatusCode.INVALID_ARGUMENT, "invalid_input"),
                ("x" * 4096, grpc.StatusCode.INVALID_ARGUMENT, "invalid_input"),
                (str(uuid4()), grpc.StatusCode.NOT_FOUND, "project_not_found"),
            ):
                with self.subTest(code=code), self.assertRaises(grpc.RpcError) as failure:
                    client.GetProject(projects.GetProjectRequest(project_uid=value), metadata=metadata, timeout=2)
                self.assertEqual(failure.exception.code(), status)
                trailing = dict(failure.exception.trailing_metadata())
                self.assertEqual((trailing["lighthouse-code"], trailing["lighthouse-outcome-unknown"]), (code, "false"))

    def test_two_admitted_slow_calls_do_not_block_status_or_cancel_with_watch_open(self):
        watch, release = _IdleWatch(), Event()
        entered = {name: Event() for name in ("first", "second")}
        def poll(attempt):
            """Hold the two admitted calls and reject any third call entering the Service."""
            entered[attempt].set()
            if not release.wait(8):
                raise AssertionError("slow fixture wait expired")
            return _snapshot(attempt)
        workflow = SimpleNamespace(credential_probe=None, authorization=SimpleNamespace(
            poll=poll, status=_snapshot, cancel=lambda uid: _snapshot(uid, "cancelled")))
        with self.connect(workflow=workflow, watch=watch) as (channel, metadata):
            client = GithubAuthorizationServiceStub(channel)
            stream = CommunicationsServiceStub(channel).WatchChanges(
                communication.WatchChangesRequest(project_uid=str(uuid4()), limit=10),
                metadata=metadata, timeout=7)
            pending = []
            try:
                self.assertTrue(watch.entered.wait(2))
                pending = [client.PollAuthorization.future(github.PollAuthorizationRequest(attempt_id=name),
                    metadata=metadata, timeout=7) for name in entered]
                self.assertTrue(all(event.wait(2) for event in entered.values()))
                with self.assertRaises(grpc.RpcError) as rejected:
                    client.PollAuthorization(github.PollAuthorizationRequest(attempt_id="third"),
                                             metadata=metadata, timeout=2)
                self.assertEqual(rejected.exception.code(), grpc.StatusCode.RESOURCE_EXHAUSTED)
                trailers = dict(rejected.exception.trailing_metadata())
                self.assertEqual((trailers["lighthouse-code"], trailers["lighthouse-outcome-unknown"]), ("busy", "false"))
                status = client.GetAuthorization(github.GetAuthorizationRequest(attempt_id="first"),
                                                 metadata=metadata, timeout=2)
                cancel = client.CancelAuthorization(github.CancelAuthorizationRequest(attempt_id="first"),
                                                    metadata=metadata, timeout=2)
                self.assertEqual((status.authorization.status, cancel.authorization.status), ("pending", "cancelled"))
                self.assertTrue(all(not call.done() for call in pending))
            finally:
                release.set()
                watch.release.set()
                stream.cancel()
            self.assertEqual([call.result(timeout=2).authorization.attempt_id for call in pending], ["first", "second"])
