# Lighthouse architectural bindings

These bindings apply [Craig Architecture](standards/README.md) to Lighthouse.
Reusable standards define ownership and transaction principles; the technologies,
paths and current implementation below are project-specific.

## Required placement and conventions

| Concern | Lighthouse binding |
| --- | --- |
| Python | 3.15+, absolute `src.backend` imports, meaningful Google-style production docstrings; no installation/PYTHONPATH workaround. |
| Native application values | Cohesive modules in `src/backend/domain/`; no persistence, Pydantic or transport dependencies. |
| Application errors | `domain/errors/`; human-readable Python failure text is in `domain/errors/messages.py`. Preserve exception types and machine-readable codes. `PersistenceError` is the single sanitized operational storage error, with an uncertain-outcome flag. |
| Application Protocols | `services/contracts/`, documenting behavior and failures. Explicit constructor/function injection. |
| Service input/output | Frozen validated Pydantic models in `services/models/`, translated explicitly to/from native values. |
| Persistent identities | Independent immutable `uid: UUID`, application `uuid7()`, PostgreSQL native UUID; `<entity>_uid` FKs. External provider IDs remain signed-64-bit native integers/BIGINT. |
| Runtime persistence | PostgreSQL 17, database `lighthousedb`, schema `public`, SQLAlchemy 2.x hybrid ORM/Core and Psycopg 3 only. No database selection or SQLite fallback. |
| Schema ownership | Version-controlled Alembic revisions, explicitly invoked. Application import/startup/construction/access never creates schema. |
| ORM records | `infrastructure/database/models/`; Project, Repo Account/binding, registry/public credential/audit, ProjectRole/RoleAssignment and Message journal mappings. No ORM output across the infrastructure boundary. |
| Concrete repositories | `infrastructure/database/repositories/`, sharing an explicitly injected Session. SQL/constraint translation/domain mapping, no independent commits. |
| Engine/lifecycle | `infrastructure/database/sqlalchemy/`, lazy engine, finite pool/connect/query/lock waits, health checks, request-worker Session and shutdown disposal. |
| Transactions | Application `TransactionManager.transaction(read_only=False)` Protocol. Services own boundaries; infrastructure owns mechanics. Nested scopes join; caught inner failures make the outer scope rollback-only. |

## Agent Registry implementation boundary

The integration branch implements independent Backend/Node containers with
gRPC, native Rust IPC, persistent PostgreSQL authority and transient Redis.
Desktop business operations use IPC/native gRPC; HTTP exposes health routes only.
Read the [active specification](../development/agent_registry/agent-registry-nodes-communication-spec-v3.md#72-mvp-01a-source-contract-increment)
for the consumed-symbol inventory and [contract checks](../development/__ai__.md#mvp-01a-contract-checks).

Native registry identities and initial read contracts were introduced in MVP-01A.
MVP-02A adds Project.state with an ACTIVE default and registry/credential
orchestration through consumed ports and the existing TransactionManager.
MVP-02B implements persistence, key generation and opt-in native enrollment.
MVP-03A replaces the Node status preview with injected readiness/recovery logic
and Runtime participation contracts. MVP-03B composes
the independent Node with actual PostgreSQL/Redis adapters, gRPC and official SDK listeners.
Later increments add role-addressed messaging, delivery recovery, Runtime and
Project lifecycle, conversation changes, observations and manually started
Codex/Claude Code/Dot adapters. The [assembled pilot](../development/agent_registry/mvp-04b-conversation-pilot.md#assembled-mvp-acceptance-mvp-12)
records disposable four-Runtime and recovery evidence with its limits. Craig's
final assembled acceptance and ordinary Owner deployment remain separate.

MVP-03 supplies Node composition and proof queries; MVP-06 completes
Project lifecycle. Backend/Node/Admin/migration PostgreSQL logins are separate
schema/grant responsibilities. The native pilot does not provision live logins. Runtime lock
and development-only generator dependencies remain separately pinned.

## Shared Runtime transport ownership (AR-10)

AR-10A (#187) selects one host-only helper move for B #188; it does not move
Node eligibility, authority or persistence into a Runtime adapter.

| Consumed symbol | Current owner and selected disposition |
| --- | --- |
| `deliver_to_host` | Move its unchanged receipt UID/correlation check from `services/lighthouse_node/delivery_service.py` to `infrastructure/adapters/runtime_delivery.py`. Codex and Claude host loops consume it; Node's DeliveryService does not. |
| `RuntimeGateway` | Retain the consuming Protocol in `services/contracts/communications.py`, with provider-independent positive evidence, exact-input/context, uncertainty and failure guarantees. |
| `install_tools` and wire translators/size options | Retain `services/api/communication_tools.py` and `communication_wire.py` as shared outer transport boundaries. Node/Backend listeners, Runtime bridges/adapters and fixture clients consume their existing SDK/generated-wire representations. Do not move these representations into Domain or application contracts. |

B updates every actual helper import, with no forwarding alias or generic
transport framework. Preserve the helper's executable body, six tool names and
schemas, request/response limits, error mapping and Node authority. Check the
changed import graph, exact/mismatched receipt behavior and unchanged uncertainty;
reuse existing provider acceptance for this equivalent move. The supported
provider-specific recipes remain in specification Sections 7.3, 7.11–7.12 and
7.17–7.20 and their owning adapter/operator guidance. No package move claims
independent host deployment or changes optional dependency locks.

## Current persistence implementation

The [PostgreSQL guide](../development/postgresql.md) records final schema,
constraint names, errors, provisioning and transaction behavior. Initial revision
`20261130_01` creates `public.repo_accounts`, `public.repo_account_authorizations`
and `public.projects`. `public.alembic_version` is Alembic bookkeeping, not a
domain entity. Metadata uses the default schema with the connection search path
pinned to `public`; migrations explicitly target `public`. Subsequent revisions
add registry, credential/audit, ProjectRole/RoleAssignment and Message journal
tables, lifecycle and journal revisions. There are no composite primary keys,
auto-increment identity keys or database-generated UUIDs.

One workflow/request owns a Session on one worker. Autobegin is disabled. A
short preflight verifies PostgreSQL major 17 and the exact current revision.
It ends before capabilities are yielded. Metadata GET service scopes issue
`SET TRANSACTION READ ONLY`. Every outer scope commits/rolls back and closes the
Session, releasing its connection; a later phase obtains fresh database state.
Writes cannot nest in a read-only scope. There are no savepoints or generic/implicit
transaction retries; registration has one explicit bounded database-only admission retry.

Repo Account registration retains protected tokens outside a transaction, then
atomically saves a new account and binding. Failures reconcile after rollback in
a fresh scope. Only confirmed unreferenced keys are deleted; unknown outcomes
retain the key and freeze the attempt. Reconnect preserves account fields and
binding uid; refresh commits its CAS claim before rotation and cannot overwrite
a newer reference. Project registration performs provider/protected checks outside
the final scope, then locks and revalidates binding/account metadata before the
canonical create path. No database transaction spans provider or protected-store I/O.

## Platform and pass boundaries

Lighthouse has one human owner and globally scoped logical Agent definitions.
Runtime registration, role assignments and messaging are implemented within the
single-Machine integration boundary; multi-tenancy remains outside that scope.
Use one backend process/worker; process-local device/recovery state is not
distributed idempotency. Multiple workers remain deferred.

Craig selected a GitHub-specific encrypted local store for MVP on 2026-12-07.
Native and container Backend use the same adapter behind the unchanged
CredentialStore Protocol and caller UUIDs. Use existing cryptography.Fernet,
a private Backend-only persistent directory/volume and a separately provisioned
protected installation key mounted read-only only into Backend. Tokens never enter
SQL, frontend state, logs or tracked configuration. See the
[storage handoff](../development/credential-storage.md); stronger custody is post-MVP.
Provider operations have soft elapsed gates, not hard cancellation. PostgreSQL and
the protected store do not share an atomic transaction.

The MVP Docker Engine/Compose target uses db/migrate/backend, with the native
desktop outside Docker. Root compose.yaml references versioned built images;
compose.dev.yaml alone adds source mounts/builds. PostgreSQL named storage is
project-scoped, not checkout-backed. File-backed secrets are supplied privately to
only the services needing them. Bootstrap admin, nonsuperuser migration and
restricted runtime roles are separated. Revision 20261130_02 grants runtime CRUD
on the three application tables and SELECT only on Alembic bookkeeping. Backend
startup follows healthy database and successful migration. No startup DDL.
Backend runs non-root with one worker, 0.0.0.0 inside the container and only
127.0.0.1:8000 published. Database is internal-only. Native defaults remain loopback.
Liveness is process-only; readiness checks PostgreSQL/head, not protected GitHub
capability. Infrastructure RuntimeSettings owns explicit native/structured-file
database configuration, public App/protected-key file locations, bind/port, environment and logging.
See [Docker operations](../development/docker.md) and [credential operations](../development/credential-storage.md).
The Owner provisions key and directory permissions explicitly. Startup does not
generate keys or repair missing protection; credential readiness stays separate
from DB readiness. No plaintext fallback, extra store Service or provider switch.
Legacy persistence/source/direct tests are retired; no data migration is provided.
The [Pass 4 Caddy candidate](../development/caddy.md) adds a separate internal
proxy network joined only by backend/Caddy. Caddy is not on DB/secrets/backend
outbound networks and receives no application credentials. It requires both
client-CA validation and full-leaf enrollment, then admits only bare exact
GET /health/live and GET /health/ready, stripping caller headers. Uvicorn does not
trust forwarding headers. Machine transport certificates confer no Agent or Role
identity. Native UI uses scoped IPC and the verified loopback listener. Backend HTTP remains loopback health-only.
On Engine 29, internal-only Caddy cannot publish a host listener. The Owner
approved a separate Caddy-only ingress bridge. The approved private host/client
binding has physical Windows-client health, route, direct-port, revocation and
restart evidence. The earlier permanent Owner vault and native GitHub/account/
Project workflow passed restart verification with the former vault; see the
[evidence and limits](../development/caddy-pass4-verification.md). Craig retains
final operational acceptance. That historical result does not establish the
replacement encrypted store or its ordinary Owner deployment.
Machine settings and PKI remain outside tracked files. Disposable Linux/PG/store
tests and the Owner's ordinary desktop preview remain distinct environments.

## Verification

Follow the [verification contract](../development/__ai__.md#verification-contract).
Actual PostgreSQL tests verify migrations, native identities/constraints,
multi-repository commit/rollback, nested failure, session cleanup, external-I/O
separation, refresh/reconnect and competing connections/requests. Test-owned fakes
cover application sequencing without claiming database concurrency proof.
Actual Windows and Linux dependency/test evidence, frontend/build/native checks,
the checked commit and independent review disposition belong in the PR.
