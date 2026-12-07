"""Exercise protected desktop workflows over TLS with real PostgreSQL and synthetic provider/store."""

from dataclasses import replace
from unittest.mock import patch
from uuid import UUID

import grpc
from lighthouse.backend.account_authorization.v1 import account_authorization_pb2 as auth_check
from lighthouse.backend.account_authorization.v1.account_authorization_pb2_grpc import AccountAuthorizationServiceStub
from lighthouse.backend.github_authorization.v1 import github_authorization_pb2 as github
from lighthouse.backend.github_authorization.v1.github_authorization_pb2_grpc import GithubAuthorizationServiceStub
from lighthouse.backend.project_registration.v1 import project_registration_pb2 as project_save
from lighthouse.backend.project_registration.v1.project_registration_pb2_grpc import ProjectRegistrationServiceStub
from lighthouse.backend.projects.v1 import projects_pb2 as projects
from lighthouse.backend.projects.v1.projects_pb2_grpc import ProjectServiceStub
from lighthouse.backend.repo_account_registration.v1 import repo_account_registration_pb2 as account_save
from lighthouse.backend.repo_account_registration.v1.repo_account_registration_pb2_grpc import RepoAccountRegistrationServiceStub
from lighthouse.backend.repository_discovery.v1 import repository_discovery_pb2 as discovery
from lighthouse.backend.repository_discovery.v1.repository_discovery_pb2_grpc import RepositoryDiscoveryServiceStub

from src.backend.domain.administration import OwnerAuthority
from src.backend.domain.errors.persistence import PersistenceError
from src.backend.services.account_authorization import AccountAuthorizationService
from src.backend.services.api.native_grpc import enrollment_server
from src.backend.services.github_authorization import GithubAuthorizationService
from src.backend.services.repo_account_registration import RepoAccountRegistrationService
from src.backend.services.repository_discovery import RepositoryDiscoveryService
from tests.github_fakes import Clock, Provider, Store, Timer
from tests.postgres_fixtures import PostgresTestCase
from tests.test_registry_enrollment_pg import _certificate


class NativeDesktopPersistenceTests(PostgresTestCase):
    """Use real durable records and native transport; no live GitHub or OpenBao."""

    def test_reconcile_a_committed_project_with_lost_response_without_replaying_save(self):
        clock, store = Clock(), Store()
        provider = Provider(clock)
        exact_id = 2**53 + 1
        provider.repository_rows = (replace(provider.repository_rows[0], github_repository_id=exact_id),)
        authorization = GithubAuthorizationService(provider, store, now=clock, timer_factory=Timer)
        access = AccountAuthorizationService(provider, store, now=clock)
        app = self.app(authorization=authorization,
                       registration=RepoAccountRegistrationService(authorization, store, now=clock),
                       account_authorization=access, discovery=RepositoryDiscoveryService(access, provider, monotonic=clock))
        work = app.state.desktop_workflow
        cert, key = _certificate()
        token = b"synthetic-native-desktop-pg-owner-token"
        auth = (("authorization", "Bearer " + token.decode("ascii")),)

        with enrollment_server(app.state.database, "127.0.0.1:0", certificate=cert, private_key=key,
                               token=token, desktop_workflow=work) as port:
            with grpc.secure_channel(f"localhost:{port}", grpc.ssl_channel_credentials(root_certificates=cert)) as channel:
                def call(method, request):
                    """Use the same synthetic Owner gate and bounded native requests."""
                    return method(request, metadata=auth, timeout=7)

                flow = GithubAuthorizationServiceStub(channel)
                attempt = call(flow.StartAuthorization, github.StartAuthorizationRequest()).authorization
                self.assertEqual(attempt.status, "pending")
                clock.advance(5)
                self.assertEqual(call(flow.PollAuthorization, github.PollAuthorizationRequest(
                    attempt_id=attempt.attempt_id)).authorization.status, "authorized")
                options = call(flow.GetCandidates, github.GetCandidatesRequest(attempt_id=attempt.attempt_id)).candidates
                candidate = next(value for value in options if value.login == "synthetic-user")
                account = call(RepoAccountRegistrationServiceStub(channel).RegisterAccount,
                    account_save.RegisterAccountRequest(attempt_id=attempt.attempt_id, candidate_id=candidate.candidate_id,
                                                        label="Disposable")).registration.account
                self.assertEqual(call(AccountAuthorizationServiceStub(channel).CheckAuthorization,
                    auth_check.CheckAuthorizationRequest(repo_account_uid=account.uid)).authorization.state, "completed")
                repositories = RepositoryDiscoveryServiceStub(channel)
                lookup = discovery.DiscoverRepositoriesRequest(repo_account_uid=account.uid)
                self.assertEqual([(row.github_repository_id, row.already_registered)
                                  for row in call(repositories.DiscoverRepositories, lookup).repositories], [(exact_id, False)])
                save = ProjectRegistrationServiceStub(channel)
                persist = work.project_registration.register

                def cut_response(*args, **kwargs):
                    """Commit through normal Service behavior, then withhold confirmation."""
                    persist(*args, **kwargs)
                    raise PersistenceError(outcome_unknown=True)

                with patch.object(work.project_registration, "register", side_effect=cut_response) as cut:
                    with self.assertRaises(grpc.RpcError) as lost:
                        call(save.RegisterProject, project_save.RegisterProjectRequest(repo_account_uid=account.uid,
                             github_repository_id=exact_id, name="Disposable native save", description="Retained"))
                    self.assertEqual(lost.exception.code(), grpc.StatusCode.UNAVAILABLE)
                    meaningful = dict(lost.exception.trailing_metadata())
                    self.assertEqual((meaningful["lighthouse-code"], meaningful["lighthouse-outcome-unknown"]),
                                     ("registration_uncertain", "true"))
                    retained, = self.projects.list()
                    self.projects.delete(retained.uid, owner=OwnerAuthority())
                    metadata = ProjectServiceStub(channel)
                    self.assertEqual(list(call(metadata.ListProjects, projects.ListProjectsRequest(state=0)).projects), [])
                    reconciled = call(metadata.ListProjects, projects.ListProjectsRequest()).projects
                    self.assertEqual([(UUID(row.uid), row.github_repository_id, row.state) for row in reconciled],
                                     [(retained.uid, exact_id, 1)])
                    selected, = call(repositories.DiscoverRepositories, lookup).repositories
                    self.assertEqual((selected.already_registered, UUID(selected.project_uid), selected.project_state),
                                     (True, retained.uid, 1))
                    self.assertEqual(cut.call_count, 1)
                    self.projects.reactivate(retained.uid, owner=OwnerAuthority())
                    self.assertEqual(UUID(call(metadata.GetProject, projects.GetProjectRequest(
                        project_uid=str(retained.uid))).project.uid), retained.uid)
