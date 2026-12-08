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

Alembic alone creates/evolves schema. Initial revision **`20261130_01`** creates tables; prior revision **`20261130_02`**
added the previous runtime grants. Registry revision **20261206_01** adds active-state
backfill, registry and public credential authority, and separates Backend/Node grants.
This is fresh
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

## Backup and restore

Use a protected destination outside Git (owner-only directory/files). Quiesce the
source first: stop the Runtime adapters and both writers, Backend and Node, and
stop any other maintenance writer. Keep them stopped until the dump is complete.
Verify the current Alembic head before backing up. With the approved source
Compose project and environment selected:

```sh
docker compose --env-file "$LIGHTHOUSE_COMPOSE_ENV" stop backend node
umask 077
(set -C; docker compose --env-file "$LIGHTHOUSE_COMPOSE_ENV" exec -T db \
  sh -c 'exec pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc --no-owner' \
  > "$LIGHTHOUSE_BACKUP_DIRECTORY/lighthousedb.dump")
```

For a deployment without the Node overlay, stop just Backend. Include the same
Compose file list used for that deployment. Verify command success and inspect the
archive with `pg_restore --list`; isolate partial output. Use the database archive
only, not a globals dump containing role or password data.

Restore to a separately named, fresh isolated Compose project/PG volume with
Backend, Node and adapters stopped. Start **only** its database so the init hook
provisions the current principals and schema permissions; do not run Alembic
into the empty database before loading this full schema-and-data archive. Use a
trusted dump at the current reviewed Alembic revision: its schema, constraints
and per-object ACLs come from that revision, not from historical role definitions.
Select the restore project's private settings before running:

```sh
docker compose --env-file "$LIGHTHOUSE_RESTORE_ENV" up -d --wait db
docker compose --env-file "$LIGHTHOUSE_RESTORE_ENV" exec -T db \
  sh -c 'exec pg_restore -U "$POSTGRES_USER" -d "$POSTGRES_DB" --no-owner \
    --role=lighthouse_migrate --exit-on-error --single-transaction' \
  < "$LIGHTHOUSE_BACKUP_DIRECTORY/lighthousedb.dump"
```

Before starting writers, verify the restored revision, schema and current
Backend/Node grants. Do not reuse an incomplete restore or restore over live data.
An archive at a different revision needs a separately reviewed migration path.
Historical recovery additionally requires fresh Redis, restored Runtime-key
revocation and complete pending-message review before resuming delivery; follow
the [historical recovery procedure](agent_registry/agent-registry-nodes-communication-spec-v3.md#65-ordinary-restart-versus-historical-restoration).
Keep [encrypted credential backups and their key](credential-storage.md) separate.
Do not automatically rewind rotating GitHub tokens after restoring PostgreSQL;
reconnect through the existing account flow when required.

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
See the registry schema below. There are no Role, Assignment or Message tables.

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
final transaction/revalidation. Provider/credential-store calls run with no database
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
confirmed owner readback; no provider/credential-store work is repeated by that retry.

Account Save recovery reads the exact committed binding/reference in a fresh
scope before declaring success or deleting a new key. If unreadable/unknown,
retain the protected entry and freeze the attempt. Project Save with a lost
acknowledgement remains unconfirmed; inspect Projects before deliberately retrying.
No atomic database/store commit or durable cross-process idempotency is promised.

## Verification and remaining passes

Follow the [verification contract](__ai__.md#verification-contract). Use actual
disposable PostgreSQL 17, not SQLite substitutes, for persistence/API proof.
Record Windows and actual Python 3.15 Linux installation/tests separately, with
zero PostgreSQL skips. The test Linux Dockerfile is not a production image.
Native synthetic verification proves desktop/backend connectivity without a real
GitHub grant or real protected credential access. Existing live acceptance is not
automatically acceptance of the new deployment.

Native and container credential composition uses [the encrypted file store](credential-storage.md),
independently from database readiness. Use actual encrypted records with disposable PG
and synthetic GitHub, not ordinary protected credentials. Legacy source/direct tests are retired, without legacy data migration.
Authenticated distributed deployment remains Pass 4.

## MVP-02B registry persistence handoff

Revision 20261206_01 implements these repository and schema boundaries. The
logins are provisioned separately. The adapter reuses the current Session/TransactionManager,
native mappings, sanitized PersistenceError and Alembic; no new storage engine.
See the [native pilot](agent_registry/mvp-02b-native-enrollment.md).

| Table | Required facts and constraints |
| --- | --- |
| machines | Application UUID uid and display name; one local row for MVP. |
| nodes | Application UUID uid, immutable machine_uid FK, desired_mode ENABLED/SUSPENDED initially ENABLED; one local row. Backend initializes identity; Node later owns desired-mode updates. |
| agents | Application UUID uid, name, description; logical grouping only, no Agent lifecycle. |
| agent_runtimes | Application UUID uid, immutable agent_uid/node_uid FKs, name, integration_key, lifecycle ENABLED/SUSPENDED/RETIRED, nullable credential_ref. Names/provider labels are not unique identity. |
| runtime_credentials | Application UUID uid, runtime_uid FK, public_key BYTEA (Ed25519 SubjectPublicKeyInfo DER), created/saved/revoked UTC timestamps. Node-owned nullable last_proven_datetime. No private material or download handles. |
| administrative_audits | Application UUID uid, action, actor, resource_uid, created_datetime UTC, safe detail. Append-only for application roles; no protected values. |
| existing projects | Add nonnullable state ACTIVE/INACTIVE; backfill existing rows ACTIVE and default new rows ACTIVE. Preserve all UID/repository/account constraints. |

Enforce the single local Machine/Node with ordinary unique constraints/indexes
(a unique constant expression is sufficient), not a new installation entity.
Machine+Node insert and audit commit atomically; competing initialization reports
RegistryConflictError. Credential identity/public key/creation facts are immutable.
Allow at most one unrevoked credential per Runtime; the current reference must
belong to that Runtime (a composite FK over credential uid/runtime_uid is suitable,
without using a composite primary key). Do not cascade-delete retained history.

RegistryRepository implements the exact native read/write methods in its Protocol;
get_runtime(for_update=True) locks the row in a write scope. save_runtime preserves
UID/Agent/Node associations; save_credential changes only save/revocation facts.
Audit uses the same Session. Reconstitute Project.state explicitly; ordinary
Project save still changes only name/description. MVP-06 introduces activity
filtering/soft-delete operations and removes the old internal physical-delete path.

Four private PostgreSQL credentials are distinct:

| Login | Concrete privilege boundary |
| --- | --- |
| lighthouse_backend | NOSUPERUSER/NOCREATEDB/NOCREATEROLE/NOINHERIT; CONNECT/USAGE, existing metadata CRUD during staged migration, registry administrative SELECT/INSERT and mutable-column UPDATE. No new registry DELETE, Node proof/mode UPDATE, DDL or audit UPDATE/DELETE. |
| lighthouse_node | Same restricted role flags; CONNECT/USAGE, necessary administrative SELECT; UPDATE only nodes.desired_mode and runtime_credentials.last_proven_datetime for this increment, and append-only audit as needed. No administrative lifecycle/key/Project writes. Later messaging grants belong to their actual capability. |
| lighthouse_admin | Craig's manual operator/bootstrap superuser, never an application login. On fresh disposable installations it may replace the existing postgres bootstrap name; retained deployments require a documented Owner-operated provisioning step, not automatic role renaming. Its password is not mounted in Backend/Node/migrate. |
| lighthouse_migrate | Separate nonsuperuser login with schema CREATE/USAGE and ownership of Alembic-managed objects; no application membership/inheritance. The only automated DDL principal. |

Keep PUBLIC database/schema privileges revoked and grant application SELECT on
Alembic bookkeeping only. Use column grants for mixed ownership; a broad table
UPDATE must not defeat them. Node authority reads must not require administrative
UPDATE merely to acquire a lock. No role DDL during application startup. Bootstrap
roles/private secrets follow the existing operator foundation; Alembic owns tables,
constraints and their grants. No fallback to the retired shared runtime credential.

Dot demonstrates the four-logins contract on disposable PostgreSQL 17 only:
Backend registration/audit succeeds but Node proof mutation fails; Node authority
reads/proof writes succeed but administrative/Project mutation fails; both runtime
logins fail DDL and audit UPDATE/DELETE; Admin can administer and migrate can run
Alembic. Do not inspect or change the Owner's live credentials/data for these checks.

## MVP-04B communications persistence handoff

Extend the same database, Session/transaction implementation and Alembic chain.
The immediately consumed native contracts are in specification
[Section 7.6](agent_registry/agent-registry-nodes-communication-spec-v3.md#76-mvp-04a-conversation-handoff).

| Table | Required mapping / ownership |
| --- | --- |
| project_roles | Backend-created UUID uid, project_uid FK, name/description, responsibilities and canonical permission strings. Node reads current definitions. |
| role_assignments | Backend-created independent UUID uid, project_role_uid/runtime_uid FKs, assigned/released UTC times. Partial unique indexes on each side while released_datetime IS NULL enforce global occupancy. Retain closed rows; no cascading deletion. |
| messages | Node-created immutable Message UID/Project/participant/content/created/reply fields, Envelope milestone fields, internal submission attribution and structured JSONB attempt/diagnostic metadata. One Message record holds Envelope state; no Envelope/Receipt/Attempt/outbox table or second UID. |

Keep original Runtime, RoleAssignment and correlation facts for every attempted
handoff even after closure. A JSONB list on the existing Message record is
sufficient; metadata snapshots are native values, not new entities. Store no
private key, Session token or Codex account credential. Use aware UTC mappings;
Message UID equality compares all seven immutable fields. Unique-UID insertion
must atomically return an identical stored value or reject conflicting reuse,
including concurrent submissions; the outer Service confirms the commit.

Order pending selection by accepted_datetime and UID. Lock only Node-owned
Message rows during claim/evidence update; persist attribution before returning
an offer. Do not hold a transaction during Redis, RPC, host or model execution.
The first slice excludes any previously attempted input from automatic delivery;
MVP-05 extends the same metadata for safe retry/recovery. No new worker framework.

Backend gets the necessary role/assignment SELECT/INSERT and atomic audit rights,
without journal writes or direct journal reads. Node gets necessary administrative
SELECT, messages SELECT/INSERT and UPDATE restricted to mutable milestone/metadata
columns. It cannot update the seven Message fields or administrative role state.
Keep both application principals nonsuperuser, without DDL/migration inheritance;
do not grant administrative UPDATE solely for locking. Migrate alone owns DDL.

Demonstrate mapping, exact duplicate/concurrent insertion, occupancy constraints,
pre-handoff attribution, milestone persistence and these grants with disposable
PostgreSQL 17. Use the same disposable installation for enrollment, Node, roles,
Owner history and the two real Codex contexts; do not seed the Owner database.

## AR-03A pending-message index handoff

Consume merged development `05058f160c6832c486cf3c21b9126369ec5bdbae`.
AR-03B (#174) appends revision `20261208_01` after baseline head `20261207_02`;
released migration files remain unchanged. No application API or domain type is
needed. The only production changes are the new reversible revision and existing
`MessageRecord` index metadata in infrastructure.

`CommunicationsRepository.pending` selects one recipient role and PENDING status,
optionally adds the exclusive `(accepted_datetime, uid) > (:time, :uid)` keyset,
orders by those two keys, limits the page and locks its Message rows FOR UPDATE.
It intentionally includes attempted PENDING records. The existing index's extra
`attempts = '[]'::jsonb` predicate cannot cover that population. Upgrade replaces
only `public.ix_messages_pending_role` with this nonunique B-tree definition:

```sql
CREATE INDEX ix_messages_pending_role
    ON public.messages (recipient_role_uid, accepted_datetime, uid)
    WHERE status = 'PENDING';
```

Downgrade to `20261207_02` restores the same name/key order with
`WHERE status = 'PENDING' AND attempts = '[]'::jsonb`; re-upgrade restores the new
definition. Keep ORM metadata consistent with the new head. Use ordinary
transactional index replacement through Alembic, with normal DDL/write blocking;
no concurrent/online rebuild or startup DDL is promised. Rows, identities/FKs,
attribution, revision sequence and Backend/Node/migration/Admin grants are unchanged.
The existing DeliveryService retains all eligibility, retry/backoff and Owner-review
decisions; do not move them into the index or change pending-recovery queries.

B demonstrates upgrade/downgrade/re-upgrade on owned PostgreSQL 17, inspecting
installed keys/predicates and preserving Message/attempt snapshots and grants.
Run locked repository reads as the existing fixture Node principal; reuse the
current grant/provisioning checks rather than creating another role framework.
Exercise the real repository with never-attempted and attempted PENDING rows,
same-time UUID tie-breaks across multiple keyset pages, other-role rows and retained
READ history. Verify no duplicate/gap, no history mutation and unchanged eligibility
and recovery behavior, reusing current regression checks where appropriate.

After representative loading/ANALYZE, capture the actual repository SQL/bound
parameters for plan evidence, including FOR UPDATE and a subsequent keyset page.
Include bounded repeated use of the same Psycopg connection under default planner
settings, rather than relying on a single fresh-connection EXPLAIN. Record actual
session/planner behavior; a generic-plan comparison may explain its limitation,
but is not a universal requirement. If the warmed actual query fails to use the
index on the selective analyzed fixture, report that evidence before changing
query or driver settings. Show the corrected index is applicable
and that the old predicate does not cover attempted rows. Do not assert a universal
plan, millisecond target, or index scan on a tiny table; a forced or literal-only
plan is not sole evidence of the actual caller. Bound this to the existing index;
extra recovery indexes, queue changes and tuning frameworks are outside AR-03.
