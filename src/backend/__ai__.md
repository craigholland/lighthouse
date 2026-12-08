# Backend Local Contract

## Last Verified (CI)

No CI is configured. Local commands and exact checked-head results belong in the
PR; follow the [verification contract](../../docs/development/__ai__.md#verification-contract).

## Scope

`src/backend/`: native domain, application models/contracts/services, API composition,
PostgreSQL infrastructure, GitHub provider and the selected encrypted local-store boundary.
Legacy persistence and platform credential implementations are retired.

## Purpose

Serve one owner's Workspace, protected GitHub Repo Account / Project workflows
and Runtime administration. The independent Node owns authenticated participation,
observations and role-addressed communications. Preserve immutable identity and
associations, exact provider IDs, authorization freshness and safe recovery.

## Architectural Rules

Tranche 1 bounded recovery consumes
[specification 7.16](../../docs/development/agent_registry/agent-registry-nodes-communication-spec-v3.md#716-ar-04a-bounded-recovery-handoff).
Services consume sanitized PersistenceError metadata; only infrastructure can
establish a recognized rolled-back statement failure. Native adapters share one
finite exact-Submit retry path; TakeNext and host input remain separate mutations.

- Follow [Craig Architecture](../../docs/architecture/standards/README.md) and
  [Lighthouse bindings](../../docs/architecture/lighthouse-bindings.md).
- Domain values/errors have no framework or infrastructure dependencies. Service
  Protocols live in contracts; Pydantic models in models. Use absolute imports and
  meaningful Google-style docstrings for modules/classes/all explicit callables.
- Keep human-readable Python exception and sanitized failure-response text in
  `domain/errors/messages.py`, grouped by failure area/type. Preserve existing
  wording and machine-readable codes. Use named placeholders for safe context;
  never interpolate credentials or raw provider/storage diagnostics.
- Services receive repositories and the transaction capability explicitly. The
  API is the outer wiring boundary; no concrete storage dependencies in services.
- Services own transaction boundaries. Infrastructure shares one injected Session
  across repositories, with autobegin disabled, worker affinity and explicit
  commit/rollback/close. Nested joins do not commit; inner failure marks rollback-only.
  Read scopes are PostgreSQL READ ONLY; writes cannot join them.
- End preliminary database reads before provider/store calls. Fresh final scopes
  revalidate metadata. Never hold a database transaction during external I/O.
- Account plus new binding is atomic. Protected storage is separate; unknown
  commit recovery retains the key and prevents blind reposting. Refresh CAS claims
  commit before rotation; reconnect preserves account and binding identity.
- PostgreSQL 17 only, `lighthousedb.public`; Alembic is sole schema authority.
  Import/construction/startup/access do no DDL. No SQLite switch/fallback.
- UUID keys are application-generated and immutable. Project owner/repository
  association is permanent; normal updates only replace name/description.
- Preserve the native Owner gate, bounded requests, curated errors and local health Host/no-store.
  Tokens never enter SQL/public models/frontend/logs. Real protected credentials
  are never accessed by automated tests. Public App config and protected
  installation-key files are externally configured, separately from DSN/password.

## MVP-01/02/03 source contracts and enrollment boundary

AR-01A adds the native host-only ConfirmDelivery wire contract; see
[specification 7.15](../../docs/development/agent_registry/agent-registry-nodes-communication-spec-v3.md#715-ar-01a-delivery-confirmation-handoff).
AR-01B supplies its Service/transport/adapter behavior and actual Node evidence.
Keep six Agent tools and permission-gated legacy Acknowledge/READ. Host DELIVERED
confirmation matches the original Runtime/attempt under a current Session and
does not grant READ or restore role authority; generated schema is not acceptance.

- domain/registry.py defines stable native Machine, Node and AgentRuntime values;
  Agent remains the existing logical grouping. domain/node_status.py owns desired
  availability; models/node_status.py separates it from observed readiness.
  Project.state is backfilled and reconstituted as ACTIVE for existing Projects;
  MVP-06 implements lifecycle operations. The native desktop exposes retained state.
- RegistryService uses RegistryRepository, AdministrativeAuditRepository and the
  existing TransactionManager for atomic administrative registration.
- RuntimeCredentialService uses those same worker-local ports, RuntimeKeyGenerator
  and optional RuntimeProofReader. Composition injects one process-local
  RuntimeCredentialDownloads buffer into worker-local Services; never share a
  database Session. Secret-bearing Service models go only to native Rust.
- NodeAvailabilityService coordinates actual injected readiness probes; its
  get_status is a query, reconcile is an explicit startup/recovery command.
  Worker-local instances share only NodeProcessState and infrastructure clients,
  never database Sessions. Missing identity/mode stays unknown/unready.
- RuntimeParticipationService consumes NodeRepository, RuntimePresence and
  RuntimeSignatureVerifier for current-key proof, one-current Session, heartbeat,
  self-access and voluntary disconnect. No Redis/crypto call occurs in a SQL scope.
  PostgreSQL loss blocks all Runtime operations. The Node __main__ entry
  point composes real SDK/gRPC/health interfaces with worker-local SQL scopes.
- proto/ contains wire contracts consumed by registry/status and desktop clients.
  Generated Python/Rust classes are build artifacts and never enter Domain or
  Service imports. HTTP serves health; the configured native TLS listener
  translates the published contracts. Four serving threads and eight admitted
  RPCs bound that listener. At most two slow desktop operations run at once;
  short metadata/status/cancel calls bypass their gate. Keep the enrollment
  unary guard and single conversation watch; hold no guard across watch waits.
- Keep administrative writes Backend-owned and communication/operational writes
  Node-owned. PostgreSQL remains persistent authority; approved Redis is transient.
  No transaction may span Redis/host/provider I/O.

See specification 7.4 and the [PostgreSQL handoff](../../docs/development/postgresql.md#mvp-02b-registry-persistence-handoff)
for enrollment; specification 7.5 and the Docker guide define the Node handoff.

MVP-04A adds native Message/Envelope/RoleAssignment values, injected
ProjectParticipation/Messaging/Delivery/Conversation behavior and role-safe wire/IPC
contracts. The [conversation handoff](../../docs/development/agent_registry/agent-registry-nodes-communication-spec-v3.md#76-mvp-04a-conversation-handoff)
defines exact consumers, the Owner-approved manual Codex adapter and evidence
limits. MVP-04B supplies persistence/adapters and actual working-context proof.
The Node journal owns durable acceptance and retained attempt attribution;
outward poll/host I/O follows commit. Historical receipts grant no role authority.

MVP-05A adds native handoff outcome/backoff policy and DeliveryService
report_outcome/request_retry/recover contracts, plus journal/queue amendments.
See [the bounded handoff](../../docs/development/agent_registry/agent-registry-nodes-communication-spec-v3.md#77-mvp-05a-delivery-reliability-handoff).
MVP-05B supplies JSONB persistence, safe eligible polling, Stream consumption/
reconstruction, Runtime reporting and the protected native retry wiring. The
existing Message/Envelope and three statuses remain unchanged; no Attempt table,
outbox, generic retry engine or new infrastructure is authorized.

Runtime UID is persistent identity and survives restart and reauthentication.
RuntimeSession is temporary authentication; `host_context_ref` separately names
the retained integration working context. Never substitute these identifiers or
regenerate Runtime identity merely because a Session or working context changes.
Uncertain retries must retain the original Runtime/assignment/correlation and
match the original nonempty host context; a fresh context cannot inherit them.
Preserve the identity and context regression checks in
[Runtime participation](../../tests/test_runtime_participation.py) and
[delivery reliability](../../tests/test_delivery_reliability_contracts.py).

MVP-06A adds Runtime/assignment/Project lifecycle behavior through the existing
Services. See [the consumed lifecycle handoff](../../docs/development/agent_registry/agent-registry-nodes-communication-spec-v3.md#78-mvp-06a-lifecycle-handoff).
Backend reactivation confirms exact suspended-transition Node cleanup before
enabling; Node's shared authentication guard drains prior proof publication.
ProjectService.delete soft-deactivates; audit and retained-state writes share a
transaction. The lifecycle migration backfills existing suspended Runtimes. Node
clears only the exact suspended Runtime's Session and challenges; Backend uses the
existing verified Node administration channel before reactivation. Native Owner
controls use authenticated Backend RPCs. No physical Project removal or Agent cascade.

## Allowed Dependencies

MVP-11A adds the consumed desktop wire/native projections in specification 7.13.
ProjectService.list defaults ALL and optionally filters an explicit ProjectState;
native discovery retains Project state for same-UID reactivation.
Existing Services/ports, authority and transaction ownership remain. Native
adapters implement those contracts; replaced HTTP business routes are retired.
Provider calls must not hold the enrollment unary guard or SQL across external I/O.

Python >=3.15, Pydantic 2.14.4, FastAPI 0.165.0, Uvicorn 0.55.0,
SQLAlchemy 2.1.9, Alembic 1.20.1, Psycopg/binary 3.3.9; HTTPX2 2.16.2 for tests.
Root pyproject/locks own the resolution. requirements-runtime.lock is the exact
Linux production closure; requirements-dev.lock adds the same approved
test packages and Windows tzdata, with no independently resolved versions. No manager/build framework is introduced.
Domain imports none of these libraries. The approved MVP replacement uses existing
cryptography.Fernet behind CredentialStore, with no new runtime dependency.
CredentialStoreSettings is the native infrastructure input; B implements/wires the
same adapter for native and container Backend. Follow the
[storage handoff](../../docs/development/credential-storage.md), including actual
encrypted retention/restart checks with test-owned credentials. OpenBao is deferred;
its staged source/configuration is retired by the B replacement, not a provider switch.

## Public API / Key Exports

- Native Project, RepoAccount, Agent, ProjectRole and permission definitions remain
  unchanged. Authorization values are backend-only; protected fields stay redacted.
- `ProjectService(repository, transactions, audit=None)`: create through one canonical
  path; get/list; immutable descriptive update. Owner-authorized delete soft-deactivates
  and reactivate restores the same identity; both require the shared audit dependency.
- `RepoAccountService(repository, transactions)`: create/get/list owner metadata.
  Stored metadata establishes no provider access or connection health.
- `TransactionManager.transaction(read_only=False)`: application-owned context boundary,
  no ORM/Connection exposed; outer scope commits/rolls back and nested scopes join.
- Repository Protocols consume/return native values. Known identity/missing/association
  failures retain their specific errors; operational failures use sanitized
  `PersistenceError`. See [detailed guarantees](../../docs/development/postgresql.md#failure-and-concurrency-semantics).
- GithubAuthorizationService owns finite device attempts/candidates; registration
  owns explicit owner Save/protected retention/recovery. AccountAuthorizationService
  owns retained-access verification/refresh and database-only final checks.
- RepositoryDiscoveryService owns current owner-scoped repository observations;
  ProjectRegistrationService freshly verifies each Save and joins canonical creation.
- Infrastructure `RuntimeSettings.from_environment()` centralizes explicit
  configuration. Native database URL or structured target/password-file input,
  safe representations/errors, loopback bind default and bounded file reads.
- `api.project_api.create_app(database_url=None, *, settings=None, ...)`
  creates lazy database configuration and explicit workflow wiring. Sync requests
  create/use/close Sessions on their worker; lifespan disposes the engine.
- Native desktop methods use verified local TLS/Owner authority and worker-local
  read-only metadata scopes. See the [authorization](../../docs/development/github-authorization.md#local-api-and-state-ownership)
  and [registration](../../docs/development/repository-registration.md#native-desktop-contract)
  contracts for bounded input, exact IDs and curated failures. Backend HTTP is
  health-only; there is no fallback desktop transport.

- GET `/health/credentials` is separately probed, sanitized protected-store readiness hint,
  not GitHub authorization. Probes run after admitted native request validation
  and before database access; status/cancel/metadata remain local.
- GET `/health/live` is process-only; `/health/ready` checks PostgreSQL 17/exact
  Alembic head in a readonly scope. Both are no-store and expose no internal errors;
  neither establishes GitHub credential readiness.
- CLI resolves RuntimeSettings once, accepts `--port` and a narrow `--host`
  override, with native loopback default. Containers explicitly select 0.0.0.0;
  Compose publishes backend only on 127.0.0.1. One Uvicorn worker, no access/SQL
  parameter logs. Proxy-header processing is explicitly disabled regardless of
  ambient forwarding settings. Caddy strips caller headers, sets local Host and
  admits only the two safe health GETs; the local HTTP Host guard remains.
  `--database` file selection is removed; no database is discovered or provisioned.

## File Index

| Path | Responsibility |
| --- | --- |
| `domain/`, `domain/github/`, `domain/errors/` | Native values/identities/permissions and application failure vocabulary. |
| `services/contracts/`, `services/models/` | Inward-owned capabilities and validated application representations. |
| `services/*service.py`, authorization/registration/discovery modules | CRUD and short multi-phase use-case sequencing. |
| `services/api/` | Health HTTP, protected native translation and explicit graph wiring. |
| `infrastructure/configuration.py`, `container_health.py` | Outer settings/secret-file bootstrap and bounded local readiness probe. |
| `infrastructure/database/models/` | Infrastructure-only declarative records. |
| `infrastructure/database/repositories/` | PostgreSQL SQL/mapping/constraint translation, no autonomous commits. |
| `infrastructure/database/sqlalchemy/` | Base/naming, lazy engine, Sessions and concrete transactions. |
| `infrastructure/adapters/github/` | GitHub provider and selected narrow encrypted-file CredentialStore adapter; no business policy. |
| `../../migrations/` | Alembic schema history and explicit external configuration. |

## Known Gaps / Future-State Notes

Single owner, one backend process/worker, loopback API. Process-local attempts,
recovery and soft provider timing bounds remain. No joint database/store
transaction or distributed idempotency. Runtime authentication and messaging are
implemented on the authorized integration branch; automatic orchestration remains
deferred. Local Docker/Compose is implemented; missing credential protection leaves
metadata/database readiness usable. Caddy uses
its internal proxy plus the Owner-approved separate ingress bridge. The approved
external host/client binding and prior vault/native GitHub workflow have
physical and restart [verification evidence](../../docs/development/caddy-pass4-verification.md),
with final operational acceptance reserved to Craig. No remote
metadata/credential API or machine-to-Agent identity mapping.
See [Caddy operations](../../docs/development/caddy.md). No legacy data migration is provided.
Unmerged implementation is not authority to replace the Owner's live app/data.

## Cross-Folder Contracts

The [frontend](../frontend/__ai__.md) receives existing wire models/statuses and
keeps exact numeric identities; it never talks directly to SQL/GitHub. Models use
native UUID/int internally; new repository IDs use decimal-string JSON. RepoAccount
github_id keeps its exact numeric-token wire contract. [Migrations](../../migrations/)
own schema, not UI reads or service construction.

## Verification Contract

MVP-10A selects the official MCP SDK's event extension and the existing private
Platform tunnel for one manually started Dot adapter. See
[specification 7.12](../../docs/development/agent_registry/agent-registry-nodes-communication-spec-v3.md#712-mvp-10a-dot-integration-handoff).
The optional host-only requirements-dot.lock adds Standard Webhooks signing only.
Run tests.test_dot_context with existing message/delivery contracts. These checks
do not prove callback delivery, Node authentication or restart recovery.

MVP-09A selects the optional official Claude SDK host adapter through
[specification 7.11](../../docs/development/agent_registry/agent-registry-nodes-communication-spec-v3.md#711-mvp-09a-claude-integration-handoff).
Its context/input helpers provide exact positive evidence only; an empty or
incomplete SDK history never proves non-acceptance or permits uncertain resend.
The six existing MCP operations, Node authority/journal and native gateway remain
the consumed contracts. Run `tests.test_claude_context` with the existing Codex
boundary/reliability checks. Unit checks use no provider credential or SDK/model;
live provider evidence uses explicitly authorized separate probes and budget.

MVP-08 wires existing availability/presence Services via
[specification7.10](../../docs/development/agent_registry/agent-registry-nodes-communication-spec-v3.md#710-mvp-08a-operation-and-observation-handoff).
Node mode/audit are Node-owned; Backend delegates. Suspension preserves Sessions.
Observation writes/read projections bind to the existing exact current Session;
stale or old-Session evidence is diagnostic UNKNOWN, never participation authority. Latest diagnostics stay in the
Node's transient Redis namespace until replacement or explicit reconciliation.
The existing registry migration already grants the Node UPDATE on desired_mode
only and INSERT on administrative audit; MVP-08 adds no grant or schema member.
The native Settings view changes intent only. The supported Codex adapter maps
existing thread status outside reasoning and sends optional reports separately
from heartbeat; report failure does not stop the normal host loop.

MVP-07 serves scoped latest-record replay and finite conversation waits in
[specification7.9](../../docs/development/agent_registry/agent-registry-nodes-communication-spec-v3.md#79-mvp-07a-conversation-replay-handoff).
Journal writes take the native PostgreSQL transaction lock before row locks;
external notifications/waits occur after SQL. PostgreSQL remains authoritative;
changed Runtime assignment views require replay, and receipts never create turns.

Use [development verification](../../docs/development/__ai__.md#verification-contract).
Actual disposable PostgreSQL tests prove storage/API/transaction behavior; provider
and credential fixtures assert no checked-out database connection during I/O.
Replacement-store acceptance establishes actual encrypted retention/restart and PG workflow separation. Record Windows and actual
Linux separately; synthetic native connectivity is not live GitHub acceptance.
