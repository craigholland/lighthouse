# PostgreSQL persistence

## Configuration and scope

PostgreSQL **17** is the sole runtime database, `lighthousedb` with the
`public` schema. Configure `LIGHTHOUSE_DATABASE_URL` externally using the
`postgresql+psycopg` scheme. Do not commit/print a real URL or put credentials in
command arguments, test fixtures or image layers. No SQLite fallback, default
database discovery or shared backend/database filesystem is required.

Selected Python 3.15 dependencies: SQLAlchemy 2.1.9, Alembic 1.20.1,
Psycopg/psycopg-binary 3.3.9, with existing Pydantic 2.14.4, FastAPI 0.165.0 and
Uvicorn 0.55.0. Psycopg is the only PostgreSQL driver. The root lock pins the
complete Windows/Linux test resolution, including Windows-only tzdata.

Use one backend process/worker. Engine construction is lazy and explicit; no
import-time connections. Pool settings are 5 retained + 5 overflow connections,
10-second pool wait, pre-ping and 5-second connect timeout. Connections pin
`search_path=public`, 15-second statement timeout and 5-second lock timeout.
These are database limits, not hard end-to-end workflow cancellation. SQL logging
is disabled and parameter hiding enabled. Shutdown disposes the engine.

## Provisioning

Provision PostgreSQL 17 and create the database/role through your approved local
operator tooling. The [Docker operator guide](docker.md) provisions PostgreSQL plus separated
bootstrap/migration/runtime roles with private file secrets. Native provisioning
remains an alternative; never run both backends on the same loopback port.
The migration role must be allowed to create/alter the three application tables
and Alembic bookkeeping in `public`. Runtime needs ordinary table access and
schema usage, not schema-creation responsibility. Keep role passwords external.

From repository root, with the isolated locked Python environment and intended
`LIGHTHOUSE_DATABASE_URL` already loaded privately:

```powershell
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m alembic current
.\.venv\Scripts\python.exe -m src.backend.services.api --port 8000
```

Alembic alone creates/evolves schema. Initial revision **`20261130_01`** creates tables; current head **`20261130_02`**
adds narrow grants for the optional pre-bootstrapped Compose runtime role. This is fresh
provisioning, not a SQLite data migration. Paths resolve from configuration/code,
not a runtime working-directory convention. If invoking outside repository root,
select the absolute alembic.ini path with `-c` and retain the project's normal
Python import context. No PYTHONPATH workaround or project installation is needed
for the documented repository-root commands.

Missing storage, wrong PostgreSQL major or mismatched/missing revision is a
visible failure. API import/startup/construction/access never runs migrations,
repairs schema or seeds records. Explicit `alembic downgrade base` drops these
tables and is appropriate only for disposable tests or separately authorized
destructive teardown. Take operator backups before evolving real data.

## Schema and mapping

All columns below are non-null. UUIDs have no database defaults: services generate
independent `uuid4()` primary keys and preserve them. External IDs use BIGINT,
retaining exact signed-64-bit integer values. Text columns are PostgreSQL TEXT.

| Table | Columns and constraints |
| --- | --- |
| `repo_accounts` | `uid UUID` PK; unique positive `github_id BIGINT`; `login`, checked `account_type` (`user`, `organization`), `label` TEXT. |
| `repo_account_authorizations` | `uid UUID` PK; unique `repo_account_uid UUID` FK to owner; positive `github_user_id`, `github_app_id`, `installation_id` BIGINT; `client_id`, unique `credential_key` TEXT; `authorized_at DOUBLE PRECISION`; checked `refresh_state` (`ready`, `refreshing`, `attention`). |
| `projects` | `uid UUID` PK; indexed `repo_account_uid UUID` FK to owner; unique positive `github_repository_id BIGINT`; `github_repository`, `name`, `description` TEXT. |
| `alembic_version` | Alembic-owned revision bookkeeping, not a domain record. |

Constraint conventions: `pk_<table>`, `fk_<table>_<column>_<target>`,
`uq_<table>_<column>`, `ix_<table>_<column>` and `ck_<table>_<descriptive_name>`.
Explicit migration DDL targets public; ORM metadata uses the default schema with
public pinned on each connection. Alembic comparison tests assert no drift.

Only infrastructure imports SQLAlchemy. Records map to native frozen Project,
RepoAccount and AuthorizationBinding values before returning; services translate
to validated output models. No ORM object leaks to domain/API. Binding reads
reject malformed stored metadata; they never infer absence from corrupt data.
There are no Agent, Role, Assignment or Message tables.

## Transaction ownership and lifecycle

`TransactionManager` is a minimal application-owned Protocol returning a context-managed
scope, with `read_only=False` by default. The API explicitly injects one concrete
manager and repositories sharing its Session into each request/workflow. No
global/current-session lookup, contextvars, generic Unit of Work or implicit
repository-owned commits. Infrastructure owns SQLAlchemy mechanics.

Disposable tests use independently generated databases, separate from lighthousedb.
Sessions are worker-owned, with `autobegin=False`, `expire_on_commit=False`.
Access outside an active transaction is rejected. A short readonly preflight
checks PostgreSQL major and exact Alembic head before yielding the workflow, then
closes its scope. Each outer service scope commits or rolls back and closes/reset
the Session, releasing its connection. Later phases read fresh state.

Nested scopes join the outer transaction; they never commit independently. A
caught inner failure marks the whole scope rollback-only and outer exit raises.
Nested reads can join writes; writes cannot join readonly scopes. Outermost reads
execute `SET TRANSACTION READ ONLY`. Cross-thread use and unmanaged pre-existing
transactions are rejected. There are no savepoints or generic/implicit transaction
retries. The explicit bounded registration admission retry is described below.

Authorization/discovery/registration follows short read → external I/O → fresh
final transaction/revalidation. Provider/vault calls run with no database
connection checked out by the workflow. New account and binding save atomically.
Protected retention precedes that scope; old-key cleanup follows confirmed commit.
Refresh claims commit before token rotation; finish is conditional on the same
reference/state. Project creation revalidates current binding/account metadata
under a row lock before joining the canonical creation path.

## Failure and concurrency semantics

| Condition | Behavior |
| --- | --- |
| Missing read / empty list | None / empty tuple, never a storage-failure fallback. |
| Missing Project update/delete | `ProjectNotFoundError`; repository delete itself returns False for absence. |
| Duplicate numeric repository | `DuplicateRepositoryError`, arbitrated by the unique constraint. |
| Missing Project owner | `ProjectRepoAccountNotFoundError`. |
| Changed permanent Project association | `ProjectAssociationError`; no write. |
| Duplicate local Project UUID / invalid native repository integer | ValueError. |
| Duplicate local/external Repo Account identity | ValueError; never replacement of metadata. |
| Missing binding owner / competing binding uid | LookupError / ValueError. |
| Other constraints, corrupt binding mapping or operational SQL failure | Sanitized domain `PersistenceError`; no SQL/parameters/DSN in public errors. |
| Commit acknowledgement failure | `PersistenceError(outcome_unknown=True)`; rollback attempt does not prove no commit. |

Project updates lock and re-read the row before descriptive replacement. Concurrent
complete replacements serialize with last-writer wins, without reassignment.
Binding reads lock existing rows until the short scope ends; absence claims no
gap lock. Refresh claim/finish are conditional compare-and-set operations. A late
refresh cannot overwrite reconnect. A concurrent first owner registration may
perform one database-only admission retry after a known identity conflict and
confirmed owner readback; no provider/vault work is repeated by that retry.

Account Save recovery reads the exact committed binding/reference in a fresh
scope before declaring success or deleting a new key. If unreadable/unknown,
retain the protected entry and freeze the attempt. Project Save with a lost
acknowledgement remains unconfirmed; inspect Projects before deliberately retrying.
No atomic database/vault commit or durable cross-process idempotency is promised.

## Verification and remaining passes

Follow the [verification contract](__ai__.md#verification-contract). Use actual
disposable PostgreSQL 17, not SQLite substitutes, for persistence/API proof.
Record Windows and actual Python 3.15 Linux installation/tests separately, with
zero PostgreSQL skips. The test Linux Dockerfile is not a production image.
Native synthetic verification proves desktop/backend connectivity without a real
GitHub grant or real protected credential access. Existing live acceptance is not
automatically acceptance of the new deployment.

Native and container credential composition uses [OpenBao](openbao.md), independently
from database readiness. Actual disposable TLS vault/PG workflow tests complement
fakes. Local [Compose startup](docker.md) and coordinated [backup/restore](openbao.md#coordinated-backup-and-restore)
are implemented. Legacy source/direct tests are retired, without legacy data migration.
Authenticated distributed deployment remains Pass 4.
