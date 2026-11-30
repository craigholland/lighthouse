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
models, Project CRUD with SQLite persistence, and its read-only HTTP boundary under
[Craig Architecture](../../docs/architecture/standards/README.md). The service
owns its storage Protocol; ProjectDB implements it using the shared SQLiteAdapter.

## Architectural Rules

- Stable domain objects, invariants, and business rules belong in `domain/`.
  Domain rules must remain independent of services, infrastructure, databases,
  providers, API transports, and presentation technologies.
- Application services coordinate use cases and use explicitly owned contracts
  defined with their inner consumers. Concrete adapters implement those contracts
  and translate external representations at the infrastructure boundary.
- Keep framework wiring at outer boundaries. `services/api/` is the FastAPI
  delivery/composition boundary and may compose ProjectService with ProjectDB
  and SQLiteAdapter. Inner services and domain objects retain their existing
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
- UI requests use an explicit existing file, read-only SQLite, and disabled
  schema initialization. Every synchronous route opens, uses and closes its
  connection within that route on one worker thread. Do not share connections
  or split ownership across dependency entry/exit workers. Writable defaults
  remain unchanged for existing callers.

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
utilities, and the existing domain Project. No additional runtime dependency,
ORM, migration system, or database framework is introduced by SQLite storage.

## Public API / Key Exports

- `Project`: frozen, slotted dataclass with UUID `id`, `name`, `description`,
  and `github_repository`.
- `ProjectRole`: frozen, slotted dataclass with UUID `id` and `project_id`,
  `name`, `description`, `responsibilities: tuple[str, ...] = ()`, and
  `permissions: frozenset[Permission] = frozenset()`.
- `Agent`: frozen, slotted dataclass with UUID `id`, `name`, and
  `description: str = ""`; independent of projects and roles.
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
  and delete raise the local `ProjectNotFoundError` when absent. Successful
  create, get, and update return ProjectModel; successful delete returns None.

- `SQLiteAdapter(database, *, read_only=False)`: owns one connection with explicit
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
- `ProjectDB(adapter, *, initialize_schema=True)`: constructs the single
  `projects` table with `CREATE TABLE IF NOT EXISTS` by default. Passing False
  skips initialization, as required by the read-only API. Its five repository
  methods return domain Projects, tuples, None, or deletion booleans per the
  Protocol. Add rejects duplicate UUIDs; save updates only and raises LookupError
  when the UUID is missing. Each operation completes its own transaction; list
  applies no business sorting policy. It never returns Pydantic models.
  Malformed stored UUID values/types become sqlite3.DataError at the row-mapping
  boundary, so the API consistently reports invalid records as sanitized 503.

- `api.project_api.create_app(database_path)`: configures only GET `/api/projects`
  and GET `/api/projects/{UUID}`, returning existing ProjectModel JSON. Missing
  Projects are 404, malformed UUIDs are 422, and unavailable/invalid databases
  or stored records produce sanitized 503 errors without paths/traces. Imports
  and app construction open no database. No writes or generated API docs exist.
- `python -m src.backend.services.api --database <existing-file> --port 8000`:
  separate Uvicorn startup on `127.0.0.1`, with port default 8000, allowlisted
  local hosts/UI origins and `Cache-Control: no-store` on successful reads.

Registries, permission enforcement and further domain behavior remain undefined.

## File Index

| Path | Responsibility |
| --- | --- |
| `domain/project.py` | Immutable project data. |
| `domain/project_role.py` | Immutable project role data and declared permissions. |
| `domain/agent.py` | Immutable global agent data. |
| `domain/permissions/_base.py` | Shared string-enum metadata construction. |
| `domain/permissions/message.py` | The three approved message permission definitions. |
| `domain/permissions/__init__.py` | Public `Permission` and `Message` exports. |
| `services/models/project.py` | Validated frozen Project input/output representations. |
| `services/project_repository.py` | Storage Protocol owned by ProjectService. |
| `services/project_service.py` | Project CRUD coordination and ProjectNotFoundError. |
| `services/api/project_api.py` | Read-only routes and per-request composition. |
| `services/api/__main__.py` | Explicit separate loopback API startup. |
| `infrastructure/database/project_db.py` | Project-specific SQLite schema, CRUD, and domain mapping. |
| `infrastructure/adapters/codex/` | Future Codex integration. |
| `infrastructure/adapters/github/` | Future GitHub integration. |
| `infrastructure/adapters/sqlite/sqlite_adapter.py` | Shared connection lifecycle and transaction scopes. |

## Known Gaps / Future-State Notes

Domain requirements beyond these data types and permission definitions are
**not yet defined**. No RoleAssignment or Message entity, messaging behavior,
other service, registry, or enforcement system exists. Only Project persistence
is implemented; additional repositories, schemas, migrations, write APIs,
production deployment, provider integrations and Python packaging await separately
approved requirements. Transaction scopes are single-threaded and non-nested;
no pooling, asynchronous access, or multi-operation service transaction is provided.
Strict non-modifying reads may reject WAL-mode databases or lock contention with
503 (observed for WAL on Windows SQLite 3.53.4). The API does not change journal
mode, checkpoint, copy or convert databases to make them readable.

## Cross-Folder Contracts

The [frontend](../frontend/__ai__.md) owns presentation and consumes only the two
Project GET routes over HTTP/JSON. [Development guidance](../../docs/development/__ai__.md)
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
production deployment or other persistence. API tests cover both routes, malformed
and missing IDs, valid empty versus failed databases, and concurrent request
ownership. Actual local API/native window observations are recorded in the PR.
Use the development contract for metadata, dependency, documentation, and Git
checks. Do not execute archived code or its tests to verify this tree.
