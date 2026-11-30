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
their read-only HTTP boundary, GitHub device authorization/verified account
registration, authorized repository discovery and fresh Project registration under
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
- ProjectCreate requires owner UUID, strict positive signed-64-bit repository ID,
  repository full name, name and description. ProjectUpdate replaces only name and
  description using `dataclasses.replace()`, preserving local/owner/repository identity
  and full name. A repository is registered at most once across all owners.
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
  or split ownership across dependency entry/exit workers. Revised writable Project
  contracts are documented below; query operations still never initialize schema.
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

- `Project`: frozen, slotted dataclass with required `uid: UUID`,
  `repo_account_uid: UUID`, `github_repository_id: int`, `github_repository: str`,
  `name: str` and `description: str`. The first three are permanent identities;
  full name is last-known GitHub metadata, while name/description are user-owned.
- `ProjectRole`: frozen, slotted dataclass with UUID `uid` and `project_uid`,
  `name`, `description`, `responsibilities: tuple[str, ...] = ()`, and
  `permissions: frozenset[Permission] = frozenset()`.
- `Agent`: frozen, slotted dataclass with UUID `uid`, `name`, and
  `description: str = ""`; independent of projects and roles.
- `RepoAccount`: frozen, slotted dataclass with local UUID `uid`, integer
  `github_id`, `login`, `account_type: Literal["user", "organization"]`, and
  `label: str = ""`. It contains no credentials or authorization state.
- `permissions.Permission`: memberless `StrEnum` base whose custom `__new__`
  associates a canonical string value and descriptive metadata.
- `permissions.Message`: only `send`, `read`, and `acknowledge`, with canonical
  values `message.send`, `message.read`, and `message.acknowledge` and their
  human-readable descriptions. This is a permission enum, not a Message entity.
- `ProjectCreate`: frozen, extra-forbidding input requiring owner UUID, numeric
  repository identity, full name, display name and description. Strict positive
  signed-64-bit integer IDs reject Boolean/float/string coercion. Strict name/full
  name strings are trimmed/nonblank; full name is owner/repository. Description is
  required, may be empty and is preserved verbatim. No live eligibility check.
- `ProjectUpdate`: only required name/description, with the same validation. Extra
  identity/association fields are rejected. No partial updates or sentinels.
- `ProjectModel`: all six fields, including required local UUID, attribute-based
  domain validation and exact Python integer identity; JSON repository IDs are
  decimal strings through signed-64-bit maximum. No connectivity fields.
- `ProjectRepository`: add/get/list/save/delete in native vocabulary. Add enforces
  a new local UUID, globally unique numeric repository and existing owner. Save
  changes only name/description; absent save raises ProjectNotFoundError, association
  mismatch ProjectAssociationError. Business conflicts are distinct from operational
  failures. No unused discovery lookup or generic framework is introduced.
- `ProjectService`: create(ProjectCreate) or complete keyword fields, get/list,
  update(UUID, ProjectUpdate) and internal delete. Field creation constructs a
  ProjectCreate and delegates to one canonical UUID/domain/add path. Updates use
  immutable replacement preserving all four identity/association fields. Missing
  get returns None; missing update/save/delete raises ProjectNotFoundError. Storage
  failures propagate. General Project update/delete HTTP endpoints remain absent;
  protected verified registration is described below.
- `RepoAccountCreate`: frozen, extra-forbidding Pydantic input; required strict
  positive integer `github_id`, strict nonblank `login`, canonical user/organization
  literal, optional strict string `label` defaulting empty. Trim login/label;
  reject nulls, booleans as numeric IDs and type coercion. No GitHub lookup occurs.
- `RepoAccountModel`: input plus required UUID `uid`, with attribute-based domain
  conversion. It represents stored metadata, not verified authorization.
- `RepoAccountRepository`: `add(RepoAccount)`, `get(UUID) -> RepoAccount | None`,
  `list() -> tuple[RepoAccount, ...]`. No inheritance or speculative queries.
- `RepoAccountService`: constructor-injected repository; internal
  `create(RepoAccountCreate) -> RepoAccountModel` generates a local UUID and stores
  a domain object. `get(UUID)` returns a model or None; `list()` returns model
  tuples. Duplicate/storage failures propagate through the repository.

- `SQLiteAdapter(database, *, read_only=False, existing_only=False)`: owns one connection with explicit
  `autocommit=False` after enabling/verifying connection-local foreign keys outside
  a transaction; writable defaults support `":memory:"` and file paths.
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
- `ProjectDB(adapter, *, initialize_schema=True)`: optionally creates only a missing
  current projects table after repo_accounts exists. Each ordinary operation requires
  recognized current DDL without Project triggers; missing/obsolete/incompatible schemas
  fail rather than replacing data. SQLite enforces non-null fields, a Repo Account FK,
  unique numeric repository ID and a positive-integer CHECK. Add translates only
  the actual repository duplicate/missing-owner/local-UUID outcomes; unrelated storage
  failures propagate. Save atomically matches the complete association and changes
  only name/description, never upserting. Canonical UUIDs and exact signed-64-bit
  integers round-trip. Each operation owns one transaction; malformed UUIDs become
  sqlite3.DataError. See [Projects](../../docs/development/projects.md) for the full
  schema, error semantics and explicit replacement command.
- `upgrade_database`: explicit existing-file backup and upgrade of recognized complete
  pre-AddProject/Pass1 graphs to uid schemas. Preserve owner UUIDs, all binding
  metadata/references/state and legitimate Projects; assign binding UUIDs once.
  Current graphs keep all records/identities without DDL or UUID generation. Unknown
  or partial graphs fail safely. Live upgrade is a deliberate Owner-authorized
  backup-first operator action, never implicit application behavior.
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
- `domain.errors.project` owns ProjectNotFoundError, DuplicateRepositoryError,
  ProjectRepoAccountNotFoundError and ProjectAssociationError. GitHub error behavior
  remains unchanged. The five Protocols retain structural typing under their
  consuming services' ownership in `services/contracts/`; Project storage guarantees
  now explicitly enforce uniqueness, an existing owner and association permanence.
- `models.registration.RegistrationResult`: frozen/slotted service output wrapping
  the existing Pydantic RepoAccountModel, already-registered flag, check timestamp
  and warning. It stays outside the pure domain to preserve its field type without
  introducing a service/Pydantic dependency there. A domain-only redesign needs
  separate Owner direction; Pass 2 changes no output fields or behavior.
- `RepoAccountRegistrationService`: fresh evidence, protected write/readback,
  existing RepoAccountService creation/reuse, binding/reconnect and truthful
  compensation/recovery. Its device-attempt service and protected store are
  injected explicitly; it does not obtain capabilities from another service.
- `AccountAuthorizationService`: reusable current App/user/installation verification,
  retained-generation checks and the existing durable refresh claim/readback policy.
  Explicit authorization checks and repository observation share this owner.
- `RepositoryDiscoveryService`: fresh authorization, complete owner-scoped repository
  observation, archive exclusion, deterministic name ordering and existing-Project
  classification by numeric repository identity. Selection JSON uses decimal-string
  external IDs; native values remain integers. Discovery is not Save authority.
- `ProjectRegistrationService`: fresh authorization/repository observation and final
  generation recheck, then one canonical ProjectService.create call. Input accepts
  account/repository IDs and descriptive text, never a client GitHub full name.
  Actual SQLite uniqueness handles competing requests; lost write acknowledgements
  propagate as unconfirmed creation, without inferred success or blind retry.
- `GithubAuthorization`: verified public App/client/slug, official device flow,
  secret-free device-token refresh, real user and fully paginated accessible
  installation owners and installation-scoped user-accessible repositories.
  Foreign/suspended installations are not candidates. Repository responses validate
  owner/identity fields and complete pagination, with a final elapsed-budget gate.
- `WindowsCredentialStore`: only database-namespaced UUID targets in Windows
  Credential Manager; unavailable/failed storage never falls back to files.
- `GithubAuthorizationDB`: explicit optional binding-table provisioning; independent
  uid and unique repo_account_uid relationship. Application creation generates the
  uid once; save requires that same uid on reconnect. Read/atomic save and refresh
  claim/completion preserve it. No tokens, implicit migrations or
  domain schema changes. See the
  [provisioning/security guide](../../docs/development/github-authorization.md).
- `api.github_api`: readiness/CSRF bootstrap, protected start/status/poll/cancel,
  candidates/refresh, one-candidate registration and explicit authorization check.
  The [endpoint table](../../docs/development/github-authorization.md#local-api-and-state-ownership)
  defines paths; Origin/session/body middleware and sanitized errors apply.
- `api.project_registration_api`: POST repository discovery (refresh may write) and
  POST Project creation, behind that same method-aware middleware. New IDs use
  canonical decimal strings, input is extra-forbidding and failures are classified.
  The [backend registration guide](../../docs/development/repository-registration.md)
  owns exact payloads, status codes, concurrency and remaining limits.

Registries, permission enforcement and further domain behavior remain undefined.

## File Index

| Path | Responsibility |
| --- | --- |
| `domain/project.py` | Immutable project data. |
| `domain/project_role.py` | Immutable project role data and declared permissions. |
| `domain/agent.py` | Immutable global agent data. |
| `domain/repo_account.py` | Immutable GitHub repository-owner metadata and local UUID. |
| `domain/github/identity.py` | Native GithubApp, GithubUser and GithubOwner identities. |
| `domain/github/authorization.py` | Native grants, tokens, bindings and verified selection/account-access evidence; secret repr redaction retained. |
| `domain/github/repository.py` | Non-persisted native GitHub repository observation; external numeric identities, no local uid. |
| `domain/errors/project.py` | Missing Project/owner, duplicate repository and association-change failures. |
| `domain/errors/github.py` | ProviderError, CredentialError and FlowError, unchanged failure vocabulary. |
| `domain/permissions/_base.py` | Shared string-enum metadata construction. |
| `domain/permissions/message.py` | The three approved message permission definitions. |
| `domain/permissions/__init__.py` | Public `Permission` and `Message` exports. |
| `services/models/project.py` | Frozen ProjectCreate, descriptive-only ProjectUpdate and full ProjectModel. |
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
| `services/repo_account_registration.py` | Protected account registration/reconnect and partial-failure policy. |
| `services/account_authorization.py` | Reusable current authorization, guarded refresh and protected-generation verification. |
| `services/repository_discovery.py` | Scoped repository observation and eligible selection classification. |
| `services/project_registration.py` | Fresh repository eligibility and delegation to canonical Project creation. |
| `services/models/repository.py` | Frozen repository selections and native registration input. |
| `services/api/project_api.py` | Read-only routes and per-request composition. |
| `services/api/github_api.py` | Guarded workflow HTTP/composition and streamed request boundary. |
| `services/api/project_registration_api.py` | Protected repository discovery/Project registration and lossless wire validation. |
| `services/api/__main__.py` | Explicit separate loopback API startup. |
| `infrastructure/database/project_db.py` | Parameterized CRUD, unique repository/owner enforcement and permanent association. |
| `infrastructure/database/project_schema.py` | Exact recognized Project DDL and non-modifying compatibility checks. |
| `infrastructure/database/upgrade_database.py` | Consolidated explicit uid graph upgrade; backup, preservation and repeat-safe verification. |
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

Test-owned Project/account/binding repositories match the affected uniqueness,
missing-owner, stable binding identity and refresh-state guarantees; dictionary
fixtures do not prove SQLite concurrency. Actual separate-connection registration
tests exercise duplicate arbitration. Provider calls have soft socket/between-page timing bounds and are not
interrupted by local cancellation. Vault/SQLite writes are not jointly atomic;
interruption can leave cleanup/reconnection work. Attempts/results/CSRF are
process-local, not durable or shared multi-worker coordination. Stronger timing,
recovery and test contracts need separately authorized implementation.

Additional product/domain functionality is not authorized by these standards.
No RoleAssignment or Message entity, messaging behavior,
registry, or enforcement system exists. Project and Repo Account persistence
and GitHub device authorization/verified registration are implemented. A real
Lighthouse App configuration and live proof are deployment operations; the Owner
confirmed the live Repo Account workflow before this pass. Fixtures remain distinct
from live evidence. Backend discovery/fresh Project registration are implemented;
the [Add Project UI](../../docs/development/add-project.md) consumes them with
guarded Save and recovery. Live acceptance requires Owner repository selection
and approval per Save. Account editing/deletion,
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
supplies ProjectDB and SQLiteAdapter explicitly to the service and
tests actual in-memory and temporary file-backed SQLite, failure propagation,
rollback, and cleanup. The Project mock remains test-owned with targeted contract
conformance. [`tests/test_database_upgrade.py`](../../tests/test_database_upgrade.py)
executes the explicit command on isolated files, including safe re-execution and
rollback. No live database replacement or protected credential access is allowed.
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
