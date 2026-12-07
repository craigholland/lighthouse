"""Expose the existing desktop workflows through the native Owner boundary."""

import re
from threading import BoundedSemaphore
from uuid import UUID

import grpc
from pydantic import ValidationError
from lighthouse.backend.account_authorization.v1 import account_authorization_pb2 as auth_check
from lighthouse.backend.desktop.v1 import desktop_pb2 as public
from lighthouse.backend.github_authorization.v1 import github_authorization_pb2 as github
from lighthouse.backend.participation.v1 import participation_pb2 as participation
from lighthouse.backend.project_registration.v1 import project_registration_pb2 as save_project
from lighthouse.backend.projects.v1 import projects_pb2 as projects
from lighthouse.backend.repo_account_registration.v1 import repo_account_registration_pb2 as save_account
from lighthouse.backend.repo_accounts.v1 import repo_accounts_pb2 as accounts
from lighthouse.backend.repository_discovery.v1 import repository_discovery_pb2 as discovery

from src.backend.domain.errors import messages as error_messages
from src.backend.domain.errors.github import CredentialError, FlowError, ProviderError
from src.backend.domain.errors.persistence import PersistenceError
from src.backend.domain.errors.project import DuplicateRepositoryError, ProjectNotFoundError, ProjectRepoAccountNotFoundError
from src.backend.domain.project import ProjectState
from src.backend.services.models.repository import ProjectRegistration
from src.backend.services.project_service import ProjectService
from src.backend.services.repo_account_service import RepoAccountService

_STATE = {ProjectState.ACTIVE: participation.PROJECT_STATE_ACTIVE, ProjectState.INACTIVE: participation.PROJECT_STATE_INACTIVE}
_FILTER = {wire: native for native, wire in _STATE.items()}
_FLOW = {
    "account_not_found": grpc.StatusCode.NOT_FOUND,
    "repository_inaccessible": grpc.StatusCode.NOT_FOUND,
    "credential_store": grpc.StatusCode.UNAVAILABLE,
    "storage": grpc.StatusCode.UNAVAILABLE,
    "registration_uncertain": grpc.StatusCode.UNAVAILABLE,
    "credential_cleanup": grpc.StatusCode.UNAVAILABLE,
    **dict.fromkeys(("unconfigured", "unknown_attempt", "inactive_attempt", "invalid_candidate",
                     "not_authorized", "identity_changed", "metadata_conflict", "busy",
                     "authorization_missing", "reconnect", "repository_archived"), grpc.StatusCode.FAILED_PRECONDITION),
}


def _abort(context, status, code, *, unknown=False, retry_after=None):
    """Send only fixed public classification and bounded retry metadata."""
    metadata = [("lighthouse-code", code), ("lighthouse-outcome-unknown", str(unknown).lower())]
    if retry_after is not None:
        metadata.append(("lighthouse-retry-after", str(max(1, min(retry_after, 2**31 - 1)))))
    context.set_trailing_metadata(tuple(metadata))
    context.abort(status, error_messages.DESKTOP_REQUEST_COULD_NOT_BE_COMPLETED)


def _project(value):
    """Project retained identity and explicit lifecycle without JSON serialization."""
    return public.Project(uid=str(value.uid), repo_account_uid=str(value.repo_account_uid),
                          github_repository_id=value.github_repository_id, github_repository=value.github_repository,
                          name=value.name, description=value.description, state=_STATE[value.state])


def _account(value):
    """Project the public Repo Account, retaining the exact provider ID."""
    return public.RepoAccount(uid=str(value.uid), github_id=value.github_id, login=value.login,
                              account_type=value.account_type, label=value.label)


def _authorization(value):
    """Translate the existing sanitized device snapshot without provider credentials."""
    fields = ("attempt_id", "status", "message", "user_code", "verification_uri", "expires_in",
              "next_poll_in", "can_save", "installation_url")
    result = public.AuthorizationState(**{key: value[key] for key in fields if value[key] is not None})
    if value["authorized_user"] is not None:
        result.authorized_user.id = int(value["authorized_user"]["id"])
        result.authorized_user.login = value["authorized_user"]["login"]
    return result


def _repository(value):
    """Project an eligible repository and its retained Project classification."""
    result = public.RepositorySelection(
        github_repository_id=value.github_repository_id, github_owner_id=value.github_owner_id,
        name=value.name, full_name=value.full_name, description=value.description, private=value.private,
        already_registered=value.already_registered,
    )
    if value.project_uid is not None:
        result.project_uid = str(value.project_uid)
    if value.project_state is not None:
        result.project_state = _STATE[value.project_state]
    return result


class NativeDesktopRPC:
    """One adapter for seven narrow services, sharing only process-owned workflow state."""

    def __init__(self, services, workflow):
        """Reuse native authorization and the process-owned desktop workflow instances."""
        self.services = services
        self.workflow = workflow
        self.slow_calls = BoundedSemaphore(2)

    def _call(self, request, context, operation, *, slow=False, mutation=False):
        """Authenticate and admit before touching provider, credential store, or worker-local SQL."""
        self.services.authorize(context, desktop=True)
        if request.ByteSize() > 4096:
            _abort(context, grpc.StatusCode.INVALID_ARGUMENT, "invalid_input")
        if not context.is_active():
            _abort(context, grpc.StatusCode.DEADLINE_EXCEEDED, "not_admitted")
        if slow and not self.slow_calls.acquire(blocking=False):
            _abort(context, grpc.StatusCode.RESOURCE_EXHAUSTED, "busy")
        try:
            if not context.is_active():
                _abort(context, grpc.StatusCode.DEADLINE_EXCEEDED, "not_admitted")
            return self._operation(context, operation, mutation=mutation)
        finally:
            if slow:
                self.slow_calls.release()

    @staticmethod
    def _operation(context, operation, *, mutation):
        """Classify an admitted operation without surfacing internal status details."""
        try:
            return operation()
        except DuplicateRepositoryError:
            _abort(context, grpc.StatusCode.ALREADY_EXISTS, "duplicate_repository")
        except (ValidationError, ValueError):
            _abort(context, grpc.StatusCode.INVALID_ARGUMENT, "invalid_input")
        except ProjectNotFoundError:
            _abort(context, grpc.StatusCode.NOT_FOUND, "project_not_found")
        except ProjectRepoAccountNotFoundError:
            _abort(context, grpc.StatusCode.NOT_FOUND, "account_not_found")
        except FlowError as error:
            status = _FLOW.get(error.code, grpc.StatusCode.FAILED_PRECONDITION)
            code = error.code if error.code in _FLOW else "authorization_unusable"
            _abort(context, status, code, unknown=code == "registration_uncertain")
        except ProviderError as error:
            if error.kind == "rate_limited":
                _abort(context, grpc.StatusCode.UNAVAILABLE, "provider_rate_limited", retry_after=error.retry_after)
            if error.kind in ("revoked", "denied", "configuration"):
                _abort(context, grpc.StatusCode.FAILED_PRECONDITION, "authorization_unusable")
            code = "provider_invalid_response" if error.kind == "invalid_response" else "provider_unavailable"
            _abort(context, grpc.StatusCode.UNAVAILABLE, code)
        except CredentialError:
            _abort(context, grpc.StatusCode.UNAVAILABLE, "credential_storage_unavailable", unknown=mutation)
        except PersistenceError as error:
            _abort(context, grpc.StatusCode.UNAVAILABLE,
                   "registration_uncertain" if mutation and error.outcome_unknown else "storage_unavailable",
                   unknown=mutation and error.outcome_unknown)
        except (OSError, LookupError):
            _abort(context, grpc.StatusCode.UNAVAILABLE, "storage_unavailable", unknown=mutation)
        except Exception:
            _abort(context, grpc.StatusCode.INTERNAL, "unavailable", unknown=mutation)

    def _storage(self, operation):
        """Open one worker-local scope; application Services own transaction phases."""
        with self.services.database.open() as scope:
            return operation(RepoAccountService(scope.accounts, scope.transactions),
                             ProjectService(scope.projects, scope.transactions), scope)

    def _ready(self):
        """Verify both metadata and binding storage without contacting GitHub."""
        def inspect(account_service, _projects, scope):
            """Check the migrated account and authorization tables in storage."""
            with scope.transactions.transaction():
                account_service.list()
                scope.bindings.get(UUID(int=0))
        self._storage(inspect)

    def _probe(self):
        """Refresh protected-storage readiness only for operations that consume it."""
        if self.workflow.credential_probe:
            self.workflow.credential_probe()

    def ListProjects(self, request, context):
        """Read the requested state; absent state intentionally means ALL."""
        def run():
            """Resolve wire presence before dispatching the state filter."""
            state = None
            if request.HasField("state"):
                state = _FILTER.get(request.state)
                if state is None:
                    raise ValueError(error_messages.INVALID_PROJECT_STATE)
            rows = self._storage(lambda _a, service, _s: service.list(state=state))
            return projects.ListProjectsResponse(projects=[_project(row) for row in rows])
        return self._call(request, context, run)

    def GetProject(self, request, context):
        """Return the retained Project in either state."""
        def run():
            """Distinguish absent Project from failed storage."""
            uid = UUID(request.project_uid)
            row = self._storage(lambda _a, service, _s: service.get(uid))
            if row is None:
                raise ProjectNotFoundError(uid)
            return projects.GetProjectResponse(project=_project(row))
        return self._call(request, context, run)

    def ListRepoAccounts(self, request, context):
        """Return only persisted Repo Account metadata."""
        return self._call(request, context, lambda: accounts.ListRepoAccountsResponse(
            accounts=[_account(row) for row in self._storage(lambda service, _p, _s: service.list())]))

    def GetRepoAccount(self, request, context):
        """Return one Repo Account without implying current authorization."""
        def run():
            """Distinguish absent account from failed storage."""
            row = self._storage(lambda service, _p, _s: service.get(UUID(request.repo_account_uid)))
            if row is None:
                raise FlowError("account_not_found")
            return accounts.GetRepoAccountResponse(account=_account(row))
        return self._call(request, context, run)

    def GetConfiguration(self, request, context):
        """Project configured prerequisites without claiming live GitHub access."""
        def run():
            """Read the existing prerequisites under slow admission."""
            self._probe()
            configured = self.workflow.authorization.configured
            try:
                self._ready()
                storage = True
            except (PersistenceError, ValueError, OSError):
                storage = False
            ready = configured and storage and self.workflow.authorization.protected_storage_available
            return github.GetConfigurationResponse(configuration=public.GithubConfiguration(
                configured=configured, can_start=ready, message="Ready to connect GitHub." if ready
                else "Configure the GitHub App, provision PostgreSQL, and configure protected credential storage."))
        return self._call(request, context, run, slow=True)

    def StartAuthorization(self, request, context):
        """Start one admitted device authorization."""
        def run():
            """Require storage readiness before asking GitHub for a device grant."""
            self._probe()
            self._ready()
            return github.StartAuthorizationResponse(authorization=_authorization(self.workflow.authorization.start()))
        return self._call(request, context, run, slow=True, mutation=True)

    def GetAuthorization(self, request, context):
        """Read status without a provider call or readiness probe."""
        return self._call(request, context, lambda: github.GetAuthorizationResponse(
            authorization=_authorization(self.workflow.authorization.status(request.attempt_id))))

    def PollAuthorization(self, request, context):
        """Let the shared workflow own timing and discard late results."""
        def run():
            """Perform at most one workflow-admitted poll."""
            self._probe()
            return github.PollAuthorizationResponse(authorization=_authorization(self.workflow.authorization.poll(request.attempt_id)))
        return self._call(request, context, run, slow=True, mutation=True)

    def CancelAuthorization(self, request, context):
        """Cancel locally through the existing workflow without waiting for provider I/O."""
        return self._call(request, context, lambda: github.CancelAuthorizationResponse(
            authorization=_authorization(self.workflow.authorization.cancel(request.attempt_id))), mutation=True)

    def _candidates(self, attempt_id, *, refresh):
        """Annotate public candidates with retained metadata, not current authority."""
        if refresh:
            self._probe()
        rows = self.workflow.authorization.candidates(attempt_id, refresh=refresh)
        known = {row.github_id: str(row.uid) for row in self._storage(lambda service, _p, _s: service.list())}
        result = []
        for key, owner in rows:
            row = public.AccountCandidate(candidate_id=key, login=owner.login, account_type=owner.account_type)
            if owner.github_id in known:
                row.repo_account_uid = known[owner.github_id]
            result.append(row)
        return result

    def GetCandidates(self, request, context):
        """Return the current verified selection without refreshing provider state."""
        return self._call(request, context, lambda: github.GetCandidatesResponse(
            candidates=self._candidates(request.attempt_id, refresh=False)), slow=True)

    def RefreshCandidates(self, request, context):
        """Perform explicit current-provider candidate refresh."""
        return self._call(request, context, lambda: github.RefreshCandidatesResponse(
            candidates=self._candidates(request.attempt_id, refresh=True)), slow=True, mutation=True)

    def RegisterAccount(self, request, context):
        """Persist one selected account through the shared verified workflow."""
        def run():
            """Project only the persistence outcome and point-in-time authorization."""
            if not re.fullmatch(r"[A-Za-z0-9_-]{32}", request.candidate_id):
                raise ValueError(error_messages.INVALID_CANDIDATE_SHAPE)
            self._probe()
            result = self._storage(lambda service, _p, scope: self.workflow.registration.register(
                request.attempt_id, request.candidate_id, request.label, service, scope.bindings,
                transactions=scope.transactions))
            return save_account.RegisterAccountResponse(registration=public.AccountRegistration(
                account=_account(result.account), already_registered=result.already_registered,
                authorization=public.AuthorizationCheck(state="completed", checked_at=result.checked_at,
                    message="Authorization completed: selected account saved with protected credentials."),
                warning=result.warning,
            ))
        return self._call(request, context, run, slow=True, mutation=True)

    def CheckAuthorization(self, request, context):
        """Check stored credentials against current provider evidence."""
        def run():
            """Preserve the existing observation vocabulary and nullable timestamp."""
            uid = UUID(request.repo_account_uid)
            self._probe()
            value = self._storage(lambda service, _p, scope: self.workflow.account_authorization.check(
                uid, service, scope.bindings, transactions=scope.transactions))
            return auth_check.CheckAuthorizationResponse(authorization=public.AuthorizationCheck(
                **{key: val for key, val in value.items() if val is not None}))
        return self._call(request, context, run, slow=True, mutation=True)

    def DiscoverRepositories(self, request, context):
        """Read eligible repositories with ACTIVE and INACTIVE registration matches."""
        def run():
            """Keep live discovery and its SQL checks in the existing Service."""
            uid = UUID(request.repo_account_uid)
            self._probe()
            rows = self._storage(lambda service, project_service, scope: self.workflow.discovery.discover(
                uid, service, scope.bindings, project_service, transactions=scope.transactions))
            return discovery.DiscoverRepositoriesResponse(repositories=[_repository(row) for row in rows])
        return self._call(request, context, run, slow=True, mutation=True)

    def RegisterProject(self, request, context):
        """Use fresh provider evidence and preserve unknown registration outcomes."""
        def run():
            """Translate exact input without accepting provider-supplied metadata from React."""
            value = ProjectRegistration(repo_account_uid=UUID(request.repo_account_uid),
                github_repository_id=request.github_repository_id, name=request.name, description=request.description)
            self._probe()
            row = self._storage(lambda service, project_service, scope: self.workflow.project_registration.register(
                value, service, scope.bindings, project_service, transactions=scope.transactions))
            return save_project.RegisterProjectResponse(project=_project(row))
        return self._call(request, context, run, slow=True, mutation=True)



def register_desktop(server, services, workflow):
    """Bind all seven named capabilities to the same authenticated native adapter."""
    from lighthouse.backend.projects.v1 import projects_pb2_grpc as projects_rpc
    from lighthouse.backend.repo_accounts.v1 import repo_accounts_pb2_grpc as repo_accounts_rpc
    from lighthouse.backend.github_authorization.v1 import github_authorization_pb2_grpc as github_authorization_rpc
    from lighthouse.backend.repo_account_registration.v1 import repo_account_registration_pb2_grpc as repo_account_registration_rpc
    from lighthouse.backend.account_authorization.v1 import account_authorization_pb2_grpc as account_authorization_rpc
    from lighthouse.backend.repository_discovery.v1 import repository_discovery_pb2_grpc as repository_discovery_rpc
    from lighthouse.backend.project_registration.v1 import project_registration_pb2_grpc as project_registration_rpc

    adapter = NativeDesktopRPC(services, workflow)
    projects_rpc.add_ProjectServiceServicer_to_server(adapter, server)
    repo_accounts_rpc.add_RepoAccountServiceServicer_to_server(adapter, server)
    github_authorization_rpc.add_GithubAuthorizationServiceServicer_to_server(adapter, server)
    repo_account_registration_rpc.add_RepoAccountRegistrationServiceServicer_to_server(adapter, server)
    account_authorization_rpc.add_AccountAuthorizationServiceServicer_to_server(adapter, server)
    repository_discovery_rpc.add_RepositoryDiscoveryServiceServicer_to_server(adapter, server)
    project_registration_rpc.add_ProjectRegistrationServiceServicer_to_server(adapter, server)
