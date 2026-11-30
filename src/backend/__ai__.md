# Backend Local Contract

## Last Verified (CI)

No CI workflow or result exists. Local domain, service, SQLite and API verification is
described below; actual checked commits and results belong in the PR, not a
fabricated CI record.

## Scope

`src/backend/` and its domain, services, and infrastructure subdirectories.
Frontend presentation and historical `_archive/` material are outside this scope.

## Purpose

Own the pure domain data types and permission definitions, Project input/output
models, Project CRUD and Repo Account create/get/list with SQLite persistence,
their read-only HTTP boundary, and GitHub device authorization/verified account
registration under
[Craig Architecture](../../docs/architecture/standards/README.md). The service
owns each storage Protocol; ProjectDB and RepoAccountDB implement them using the
shared SQLiteAdapter.

## Architectural Rules

- Reusable native application types, stable invariants and business rules belong
  in `domain/`, organized cohesively by responsibility and subject matter.
  Domain rules must remain independent of services, infrastructure, databases,
  providers, API transports, and presentation technologies.
- Apply the [Lighthouse bindings](../../docs/architecture/lighthouse-bindings.md):
  centralize application-defined exceptions in `domain/errors/` and consolidate
  application-defined Protocols in `services/contracts/`. Pydantic I/O models stay
  in `services/models/`; implementation-specific infrastructure representations
  and exclusively private execution state stay with their semantic owners.
  Do not infer ownership from decorators or introduce speculative abstractions.
- Application services coordinate use cases and depend on contracts owned by
  their inner consumers. Concrete adapters implement those contracts
  and translate external representations at the infrastructure boundary.
- Active Python production code and tests require absolute imports under the
  existing `src.backend` namespace, with no leading dots or packaging/path changes.
  Production modules, classes, constructors, methods, properties, dataclasses,
  exceptions and standalone functions require meaningful Google-style docstrings
  per the [Python contract](../../docs/architecture/standards/Craig-Architecture-Python.md#docstring-contract).
  Protocols must explain behavioral expectations and failures, not just signatures.
  Structural placement and absolute imports are implemented. Production docstrings
  cover explicit modules, classes and callables, including Protocols, overloads and
  nested delivery helpers. Maintain accurate limits rather than inferring quality
  from presence checks; Known Gaps records remaining operational/testing concerns.
- Keep framework wiring at outer boundaries. `services/api/` is the FastAPI
  delivery/composition boundary and composes each service with its database
  implementation and SQLiteAdapter. Inner services and domain objects retain their
  inward dependencies.
- `infrastructure/database/` owns domain-specific persistence SQL and record
  mapping. `infrastructure/adapters/sqlite/` owns shared SQLite connectivity,
  transaction mechanics, and connection cleanup without domain or schema
  knowledge. ProjectDB implements the existing ProjectRepository directly;
  do not introduce a second repository abstraction.
- Empty directories authorize no implementation. Contracts and functionality
  require separately approved requirements before they are defined.
- `Agent` identity is global and contains no project or role reference.
  `ProjectRole` references its project by UUID and declares immutable typed
  responsibilities and permission collections. These are data definitions,
  without runtime coercion, speculative validation, or permission enforcement.
- Translate explicitly between Pydantic representations and immutable domain
  Projects. `ProjectService` receives its repository through its constructor;
  the repository stores and returns domain objects only.
- Current Project input fields are all required. Updates replace all three
  descriptive fields using `dataclasses.replace()` and preserve the UUID.
  Future sentinel/null/value distinctions do not introduce partial updates
  or sentinel handling into these models or this service.
- ProjectDB receives SQLiteAdapter explicitly; storage failures propagate and
  never select a mock repository. ProjectDB owns the single `projects` table,
  parameterized SQL, canonical UUID text storage, and reconstruction of domain
  Projects. The service, Protocol, and domain definitions remain independent
  of this concrete storage choice.
- Metadata GET requests use an explicit existing file, read-only SQLite, and disabled
  schema initialization. Every synchronous route opens, uses and closes its
  connection within that route on one worker thread. Do not share connections
  or split ownership across dependency entry/exit workers. Writable defaults
  remain unchanged for existing callers.
- Repo Account identity is a local UUID plus a unique positive numeric GitHub
  repository-owner ID; login/label are not external identity. Stored metadata
  does not establish authorization. The internal create operation exposes no
  manual identity bypass. Verified registration uses the existing service and
  changes only an authorization binding on duplicate/reconnect. No account
  editing/deletion is implemented. RepoAccountDB owns its table/parameterized SQL; explicit
  repeatable provisioning adds that table without rebuilding Projects. Read-only
  account access must never initialize it.
- GitHub HTTP/translation and OS credentials are infrastructure, consumed through
  narrow service-owned ports. Device attempts/candidates are unpredictable,
  expiring and backend-owned; browser-supplied identity is never authority.
  Verify App metadata at attempt start; Save rechecks user/installation/owner
  evidence and explicit selection. Retained-authorization checks verify the App
  again; Save does not promise a separate fresh App metadata request.
  Accepted Cancel/expiry discards retained attempt secrets; an admitted commit
  defers that cleanup, and in-flight I/O is not interrupted. One-shot timers do no
  network polling. A consumed or uncertain attempt cannot register another owner.
- Tokens stay only in temporary backend state or Windows Credential Manager.
  SQLite retains a separate non-secret association and refresh claim. Verify
  protected retention before reporting success; preserve old bindings on failed
  reconnects. Re-read credentials after claiming refresh, securely retain rotated
  pairs, and compare the same ref/state on completion. Interrupted rotation needs
  reconnection. Metadata alone never supplies a healthy connection state.
- New workflow requests require trusted origins/session CSRF, bounded JSON and
  no-store responses. Registration/check uses existing-only writable SQLite on
  the route worker, with all initialization disabled. The four query routes keep
  their prior non-modifying ownership/safeguards. No private App key/client secret
  or installation-token management is introduced.

## Allowed Dependencies

Python 3.15 or newer is required by the root
[`pyproject.toml`](../../pyproject.toml). Pydantic 2.14.4 is the only direct
runtime validation dependency and is confined to service representations and
their validation. FastAPI 0.165.0 and Uvicorn 0.55.0 are approved for HTTP/startup;
HTTPX2 is test-only. Domain code still uses only the Python standard library:
`dataclasses`, `uuid`, `enum`, and `typing`.
Domain rules must not import provider SDKs, database/ORM types, transport models,
services, frontend code, or archived code. Inner application services must not
depend on concrete infrastructure adapters.
SQLite persistence uses only standard-library `sqlite3`, connection/context
utilities, and the domain Project/RepoAccount types. No additional runtime dependency,
ORM, migration system, or database framework is introduced by SQLite storage.
GitHub HTTPS uses standard-library urllib with fixed hosts/no redirects, response
bounds, pagination and rate backoff. Windows protected storage uses ctypes and
the OS generic credential API; no new third-party dependency or file fallback.

## Public API / Key Exports

- `Project`: frozen, slotted dataclass with UUID `id`, `name`, `description`,
  and `github_repository`.
- `ProjectRole`: frozen, slotted dataclass with UUID `id` and `project_id`,
  `name`, `description`, `responsibilities: tuple[str, ...] = ()`, and
  `permissions: frozenset[Permission] = frozenset()`.
- `Agent`: frozen, slotted dataclass with UUID `id`, `name`, and
  `description: str = ""`; independent of projects and roles.
- `RepoAccount`: frozen, slotted dataclass with local UUID `id`, integer
  `github_id`, `login`, `account_type: Literal["user", "organization"]`, and
  `label: str = ""`. It contains no credentials or authorization state.
- `permissions.Permission`: memberless `StrEnum` base whose custom `__new__`
  associates a canonical string value and descriptive metadata.
- `permissions.Message`: only `send`, `read`, and `acknowledge`, with canonical
  values `message.send`, `message.read`, and `message.acknowledge` and their
  human-readable descriptions. This is a permission enum, not a Message entity.
- `ProjectCreate`: frozen Pydantic input with required strict-string `name`,
  `description`, and `github_repository`; extra fields and nulls are rejected.
  Name and repository are trimmed; name must be nonblank and repository must
  have nonempty owner/repository components without whitespace. Description may
  be empty and is preserved verbatim. No repository existence check is made.
- `ProjectModel`: extends that input with a required UUID `id` and attribute-based
  validation of the domain Project; frozen behavior and extra-field rejection
  are inherited.
- `ProjectRepository`: narrow Protocol defining `add`, `get`, `list`, `save`,
  and `delete` using domain Projects and UUIDs.
- `ProjectService`: `create(ProjectCreate)` or keyword-only complete fields,
  `get(UUID)`, `list()`, `update(UUID, ProjectCreate)`, and `delete(UUID)`.
  Field-based creation builds a ProjectCreate and delegates to the canonical
  model path, which generates a UUID once and adds one domain object. Get
  returns None when absent; list returns a tuple in repository order. Update
  and delete raise `domain.errors.project.ProjectNotFoundError` when absent. Successful
  create, get, and update return ProjectModel; successful delete returns None.
- `RepoAccountCreate`: frozen, extra-forbidding Pydantic input; required strict
  positive integer `github_id`, strict nonblank `login`, canonical user/organization
  literal, optional strict string `label` defaulting empty. Trim login/label;
  reject nulls, booleans as numeric IDs and type coercion. No GitHub lookup occurs.
- `RepoAccountModel`: input plus required UUID `id`, with attribute-based domain
  conversion. It represents stored metadata, not verified authorization.
- `RepoAccountRepository`: `add(RepoAccount)`, `get(UUID) -> RepoAccount | None`,
  `list() -> tuple[RepoAccount, ...]`. No inheritance or speculative queries.
- `RepoAccountService`: constructor-injected repository; internal
  `create(RepoAccountCreate) -> RepoAccountModel` generates a local UUID and stores
  a domain object. `get(UUID)` returns a model or None; `list()` returns model
  tuples. Duplicate/storage failures propagate through the repository.

- `SQLiteAdapter(database, *, read_only=False, existing_only=False)`: owns one connection with explicit
  `autocommit=False`; writable defaults support `":memory:"` and file paths.
  Read-only mode uses an escaped file URI with `mode=ro`, requires an existing
  file, and never creates a missing database. Before the first read it sets
  connection-local EXCLUSIVE locking to avoid WAL shared-memory sidecar writes.
  If SQLite cannot read without side effects it fails visibly; no immutable
  fallback ignores pending WAL content. `transaction()`
  yields the connection within a non-nested scope that commits on success and
  rolls back on body or commit failure. Errors propagate. Do not retain the
  connection or commit, roll back, or close it inside the scope. The caller
  explicitly calls `close()` after use, including failed repository construction.
  Closing releases the connection and discards uncommitted work.
  Writable `existing_only=True` uses an escaped `mode=rw` file URI and cannot
  create a missing file; existing writable defaults/read-only branch are preserved.
- `ProjectDB(adapter, *, initialize_schema=True)`: constructs the single
  `projects` table with `CREATE TABLE IF NOT EXISTS` by default. Passing False
  skips initialization, as required by the read-only API. Its five repository
  methods return domain Projects, tuples, None, or deletion booleans per the
  Protocol. Add rejects duplicate UUIDs; save updates only and raises LookupError
  when the UUID is missing. Each operation completes its own transaction; list
  applies no business sorting policy. It never returns Pydantic models.
  Malformed stored UUID values/types become sqlite3.DataError at the row-mapping
  boundary, so the API consistently reports invalid records as sanitized 503.
- `RepoAccountDB(adapter, *, initialize_schema=True)`: the same shared adapter,
  with explicit optional initialization of `repo_accounts`. Canonical UUID text,
  lossless SQLite integer GitHub ID, login, checked user/organization type and
  empty-default label. GitHub ID is UNIQUE; duplicate GitHub/local IDs fail
  without replacing records. It returns only domain objects, tuples or None;
  each operation owns a transaction. Invalid stored UUIDs raise sqlite3.DataError.
  It neither initializes nor modifies the Project table. The
  [operator procedure](../../docs/development/repo-accounts.md#explicit-schema-provisioning)
  provisions an existing file deliberately; API requests pass False.

- `api.project_api.create_app(database_path)`: configures GET `/api/projects`,
  `/api/projects/{UUID}`, `/api/repo-accounts`, `/api/repo-accounts/{UUID}`,
  returning ProjectModel or RepoAccountModel JSON (lists as arrays). Missing
  records are 404, malformed UUIDs are 422, and unavailable/invalid databases
  or stored records produce sanitized 503 errors without paths/traces. Imports
  and app construction open no database. Metadata routes perform no writes;
  generated API docs remain disabled. Optional injected registration composition
  supports test-owned provider/store fixtures; production defaults use explicit
  client ID/slug configuration and native protected storage.
- `python -m src.backend.services.api --database <existing-file> --port 8000`:
  separate Uvicorn startup on `127.0.0.1`, with port default 8000, allowlisted
  local hosts/UI origins and `Cache-Control: no-store` on successful reads.
- `GithubAuthorizationService`: finite in-memory device attempts, interval-checked
  poll/verification, candidate generations, expiry/cancel and one-use selection.
  Device/user tokens never appear in public snapshots. `domain/github/identity.py`
  owns App/user/owner values; `domain/github/authorization.py` owns grants, protected
  token values, non-secret bindings and verified selection evidence. These native
  values depend only on domain/standard-library types. Backend-only secret fields
  retain `repr=False`; domain placement never authorizes public serialization.
- `domain.errors.project.ProjectNotFoundError` and the GitHub authorization errors
  in `domain/errors/github.py` retain existing inheritance, messages and metadata.
  The five Protocols live in `services/contracts/` under their consuming services'
  ownership, with unchanged method signatures and structural typing.
- `models.registration.RegistrationResult`: frozen/slotted service output wrapping
  the existing Pydantic RepoAccountModel, already-registered flag, check timestamp
  and warning. It stays outside the pure domain to preserve its field type without
  introducing a service/Pydantic dependency there. A domain-only redesign needs
  separate Owner direction; Pass 2 changes no output fields or behavior.
- `RepoAccountRegistrationService`: fresh evidence, protected write/readback,
  existing RepoAccountService creation/reuse, binding/reconnect and truthful
  compensation/recovery. Explicit check validates provider access and securely
  rotates expired tokens; successful results are point-in-time checks.
- `GithubAuthorization`: verified public App/client/slug, official device flow,
  secret-free device-token refresh, real user and fully paginated accessible
  installation owners. Foreign/suspended installations are not candidates.
- `WindowsCredentialStore`: only database-namespaced UUID targets in Windows
  Credential Manager; unavailable/failed storage never falls back to files.
- `GithubAuthorizationDB`: explicit optional binding-table provisioning, read/
  atomic save and refresh claim/completion. No tokens, implicit migrations or
  domain schema changes. See the
  [provisioning/security guide](../../docs/development/github-authorization.md).
- `api.github_api`: readiness/CSRF bootstrap, protected start/status/poll/cancel,
  candidates/refresh, one-candidate registration and explicit authorization check.
  The [endpoint table](../../docs/development/github-authorization.md#local-api-and-state-ownership)
  defines paths; Origin/session/body middleware and sanitized errors apply.

Registries, permission enforcement and further domain behavior remain undefined.

## File Index

| Path | Responsibility |
| --- | --- |
| `domain/project.py` | Immutable project data. |
| `domain/project_role.py` | Immutable project role data and declared permissions. |
| `domain/agent.py` | Immutable global agent data. |
| `domain/repo_account.py` | Immutable GitHub repository-owner metadata and local UUID. |
| `domain/github/identity.py` | Native GithubApp, GithubUser and GithubOwner identities. |
| `domain/github/authorization.py` | Native DeviceGrant, GithubTokens, AuthorizationBinding and VerifiedSelection; secret repr redaction retained. |
| `domain/errors/project.py` | ProjectNotFoundError, unchanged missing-project meaning. |
| `domain/errors/github.py` | ProviderError, CredentialError and FlowError, unchanged failure vocabulary. |
| `domain/permissions/_base.py` | Shared string-enum metadata construction. |
| `domain/permissions/message.py` | The three approved message permission definitions. |
| `domain/permissions/__init__.py` | Public `Permission` and `Message` exports. |
| `services/models/project.py` | Validated frozen Project input/output representations. |
| `services/contracts/project_repository.py` | ProjectService-owned storage Protocol. |
| `services/project_service.py` | Project CRUD using the repository contract and domain error. |
| `services/models/repo_account.py` | Validated frozen account input/output, no verification claim. |
| `services/contracts/repo_account_repository.py` | RepoAccountService-owned storage Protocol. |
| `services/repo_account_service.py` | Internal create/get/list with domain translation. |
| `services/contracts/github_provider.py` | Application-owned GitHub provider capability. |
| `services/contracts/credential_store.py` | Application-owned protected credential capability. |
| `services/contracts/authorization_binding_repository.py` | Application-owned non-secret binding storage/refresh capability. |
| `services/models/registration.py` | RegistrationResult service-output representation containing RepoAccountModel. |
| `services/github_authorization.py` | Expiring device attempts, verified candidate state and cancellation. |
| `services/repo_account_registration.py` | Protected registration/reconnect/check and partial-failure policy. |
| `services/api/project_api.py` | Read-only routes and per-request composition. |
| `services/api/github_api.py` | Guarded workflow HTTP/composition and streamed request boundary. |
| `services/api/__main__.py` | Explicit separate loopback API startup. |
| `infrastructure/database/project_db.py` | Project-specific SQLite schema, CRUD, and domain mapping. |
| `infrastructure/database/repo_account_db.py` | Repo Account schema, unique GitHub identity, insertion/read/domain mapping. |
| `infrastructure/database/github_authorization_db.py` | Non-secret association and atomic refresh claims. |
| `infrastructure/adapters/codex/` | Future Codex integration. |
| `infrastructure/adapters/github/` | HTTPS device/user/installation translation and Windows protected storage. |
| `infrastructure/adapters/sqlite/sqlite_adapter.py` | Shared connection lifecycle and transaction scopes. |

## Known Gaps / Future-State Notes

The [remediation bindings](../../docs/architecture/lighthouse-bindings.md#current-implementation-and-remaining-limits)
describe current ownership, documented contracts and retained types. Docstrings
describe actual behavior; their coverage and passing tests do not certify complete
operational readiness. `_Attempt` stays private service execution state;
Windows/provider implementation structures and API-only request/middleware types
stay with their respective boundaries. RegistrationResult stays a service-output
model because its Pydantic account field cannot move into the pure domain unchanged.
No compatibility modules, duplicate definitions or new framework are introduced.

Some test-owned repositories/bindings differ from production on duplicate/missing
writes or refresh-state reset; service tests are not complete port-conformance
proof. Provider calls have soft socket/between-page timing bounds and are not
interrupted by local cancellation. Vault/SQLite writes are not jointly atomic;
interruption can leave cleanup/reconnection work. Attempts/results/CSRF are
process-local, not durable or shared multi-worker coordination. Stronger timing,
recovery and test contracts need separately authorized implementation.

Additional product/domain functionality is not authorized by these standards.
No RoleAssignment or Message entity, messaging behavior,
registry, or enforcement system exists. Project and Repo Account persistence
and GitHub device authorization/verified registration are implemented. A real
Lighthouse App and live authorization proof remain unconfigured; fixtures are not
a live grant. Account editing/deletion, repository discovery/Project creation,
additional schemas, generalized migrations/write APIs, production deployment,
further provider integrations and packaging await separate requirements.
Transaction scopes are single-threaded and non-nested;
no pooling, asynchronous access, or multi-operation service transaction is provided.
Strict non-modifying reads may reject WAL-mode databases or lock contention with
503 (observed for WAL on Windows SQLite 3.53.4). The API does not change journal
mode, checkpoint, copy or convert databases to make them readable.

## Cross-Folder Contracts

The [frontend](../frontend/__ai__.md) owns presentation and consumes the four
metadata GET routes and guarded GitHub workflow over HTTP/JSON. [Development guidance](../../docs/development/__ai__.md)
records approved work and applicable verification. `config/` remains reserved.
[`tests/test_domain.py`](../../tests/test_domain.py) exercises the pure domain
foundation. [`tests/test_project_service.py`](../../tests/test_project_service.py)
exercises the real service through the Protocol using a dictionary-backed
test-only repository. [`tests/test_sqlite_project_repository.py`](../../tests/test_sqlite_project_repository.py)
supplies ProjectDB and SQLiteAdapter explicitly to the unchanged service and
tests actual in-memory and temporary file-backed SQLite, failure propagation,
rollback, and cleanup. The mocked repository remains test-owned and unchanged.
[`tests/test_project_api.py`](../../tests/test_project_api.py) exercises the real
API/service/SQLite path for HTTP behavior, non-modifying reads, no file/schema
creation, safe errors, concurrency and same-thread connection cleanup.
The three `test_*repo_account*` modules cover the pure model/service with test-owned
dictionary storage, actual SQLite persistence/provisioning and read-only HTTP.
Exact numeric IDs, uniqueness, Project preservation, malformed storage, WAL byte
preservation, and same-thread request ownership are included.
The GitHub unittest modules use provider/clock/store fakes and actual temporary
SQLite/API composition for device flow, state/identity/candidate security,
partial registration, refresh rotation/races and transport protections. Never
substitute mocked-provider results for live authorization evidence.

## Verification Contract

Set up the isolated Python 3.15+ environment using the
[development verification guidance](../../docs/development/__ai__.md#verification-contract),
then run from the repository root without installing a test framework:

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -p "test_*.py" -v
```

The tests import the requested source tree as namespace packages from the
repository root; no package installation or `PYTHONPATH` override is required.
They cover construction, frozen/slotted behavior, defaults, permission
collections, string values, descriptions, and membership, plus Pydantic
validation, both create signatures and canonical delegation, domain translation,
UUID generation/preservation, CRUD, and missing-project behavior. Existing
service tests use test-owned mock storage. SQLite integration tests cover the
real Project persistence slice, including file reopen, duplicate rejection,
failed writes and commits, rollback, and explicit close. They do not establish
production deployment or live GitHub authorization. API tests cover the metadata routes, malformed
and missing IDs, valid empty versus failed databases, and concurrent request
ownership. Actual local API/native window observations are recorded in the PR.
Use the development contract for metadata, dependency, documentation, and Git
checks. Documentation-only changes must preserve all executable ASTs (including
imports) after excluding docstrings/source locations; tests and protected blobs
remain unchanged. Inventory all declared scopes and manually review documentation
accuracy, not just presence. Do not execute archived code or its tests.
