# Backend Local Contract

## Last Verified (CI)

No CI is configured. Local commands and exact checked-head results belong in the
PR; follow the [verification contract](../../docs/development/__ai__.md#verification-contract).

## Scope

`src/backend/`: native domain, application models/contracts/services, API composition,
PostgreSQL infrastructure, GitHub provider and GitHub-specific OpenBao adapter.
Legacy persistence and platform credential implementations are retired. Pass 4
Windows Runtime custody is a separate, scoped Connector adapter, not a GitHub
credential-store fallback.

## Purpose

Serve one Owner's Workspace metadata, protected GitHub Repo Account / Project
registration, and the persistent Agent/Runtime/Machine Registry. Preserve immutable identity and associations, exact provider IDs,
authorization freshness and safe uncertain-outcome recovery.

## Architectural Rules

- Follow [Craig Architecture](../../docs/architecture/standards/README.md) and
  [Lighthouse bindings](../../docs/architecture/lighthouse-bindings.md).
- Domain values/errors have no framework or infrastructure dependencies. Service
  Protocols live in contracts; Pydantic models in models. Use absolute imports and
  meaningful Google-style docstrings for modules/classes/all explicit callables.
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
- Preserve local Host/Origin/session-CSRF, bounded JSON, no-store and curated errors.
  Tokens never enter SQL/public models/frontend/logs. Real protected credentials
  are never accessed by automated tests. Public App config and protected AppRole/TLS
  files are externally configured, separately from DSN/password.

## Allowed Dependencies

Python >=3.15, Pydantic 2.14.4, FastAPI 0.165.0, Uvicorn 0.55.0,
SQLAlchemy 2.1.9, Alembic 1.20.1, Psycopg/binary 3.3.9; HTTPX2 2.16.2 for tests.
Root pyproject/locks own the resolution. requirements-runtime.lock is the exact
Linux production closure, including the pinned WebAuthn verifier; requirements-dev.lock adds the same approved
test packages and Windows tzdata, with no independently resolved versions. No manager/build framework is introduced.
Domain imports none of these libraries. The OpenBao adapter uses standard-library
verified HTTPS; no new runtime dependency. Native and container composition use
the same adapter, with test-owned fakes and actual disposable TLS vault tests.

## Public API / Key Exports

- Agent retains its public native import and constructor, with the Registry lifecycle
  extension. AgentRuntime, Machine, and historical associations are native values.
  ProjectRole and permission definitions stay domain-only. Registry reads and all
  explicit Owner mutations follow the [Registry contract](../../docs/development/agent-registry-pass2.md).
  Authorization values are backend-only; protected fields stay redacted.
  The [Pass 3 lifecycle rules](../../docs/development/agent-registry-pass3-design.md#7-rotation-migration-and-lifecycle)
  extend that contract: eligible retained keys allow explicit Runtime
  reactivation, but terminated Sessions never resume. Closing an enrolled
  association retires its key; ordinary reassignment may not move an
  enrolled Runtime. Application certificate revocation is not network revocation.
  Key transitions share one-use enrollment: proof pins the source observation and
  destination leaf without opening a second interval. Fresh Owner activation
  preserves a rotation interval or closes and replaces it during migration; it
  revokes prior authority and never creates a Session. The transition receipt
  remains readable to reconcile an uncertain activation. Native Owner metadata
  reads the exact current lease binding and bounded 128-row recent histories
  without selecting secret/verifier fields or renewing Owner idle time.
  Application revocation and an Owner-reported external fresh TLS rejection are
  preserved separately; Lighthouse does not reload Caddy.
  [Protected recovery](../../docs/development/agent-registry-pass3-design.md#9-restoration-and-current-revocation-information)
  uses a bounded public inventory, independent of database/credential backups.
  Reconciliation retires prior Runtime authority, retains deny fingerprints and
  records the exact inventory digest without fabricating missing history. The
  private Windows operator observes the approved public leaf directory identified
  by its explicit Windows `LIGHTHOUSE_ALLOWED_CLIENTS_DIRECTORY` binding to the
  same Caddy allowlist, without changing or reloading Caddy. Missing protected
  capture holds recovery closed; the original digest is checked before ready.
  New Machine leaves must follow the recorded cutoff and cannot reuse prior
  public key or issuer/serial identities.
- Pass 4 gives the autonomous Connector its own protected journal, read-only
  observer and signed presence client. `ConnectorPulsePort` belongs in
  `services/contracts/runtime_connector.py`; heartbeat response and participation
  command models belong in `services/models/`. The Connector never launches,
  operates or stops the Agent host. Exact A1 retries keep the frozen issuance
  identity and sample facts; only per-dimension age may increase before the first
  signature. Reopened/queued observations without elapsed-time provenance are
  stale. Settlement uses the exact server proof interval conservatively for freshness
  without changing the signed bytes, lease or signed recovery rules.
  The 2026-12-03 Owner amendment sets presence issuance to 750/minute globally
  and per certificate, with 1,200 attempts/400 presence proofs/four combined per
  pair and all legacy controls unchanged. Forward revision `20261203_19` from
  `20261203_17` preserves existing windows; it holds downgrade above 600 rather
  than truncating charges. Historical discarded trial revision 18 is not reused.
  No runtime policy switch, native run or production migration follows from this.
  Craig selected Codex `0.173.0-alpha.4.1` for the next integration proposal on
  2026-12-03. The Windows observer pins its non-experimental schema digest
  `b10b8bc4435e24ea060b2b3f5e6126f651f6412f5c94929d3eea742b5b9d1387`
  and matching packaged helper source. Unsupported builds/schemas fail closed;
  metadata-only reads, Unknown incarnation and separate G2/G3 gates remain.
- Owner mode, integration binding, manifest/evidence and recovery remain exact,
  scoped native operations with transactional audit. Current metadata separates
  connection, health, context, operation and mode; it is not authority or proof
  that a real Agent is ready. Actual Agent/G2 and production/G3 remain gated.
- `ProjectService(repository, transactions)`: create with model or full keyword
  fields through one canonical path; get/list; immutable descriptive update; delete.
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
- GET `/api/projects`, `/api/projects/{uid}`, `/api/repo-accounts`,
  `/api/repo-accounts/{uid}` remain readonly, with 404 absence, 422 invalid UUID,
  503 unavailable/invalid storage, no-store. Valid empty data is not failed storage.
- Existing protected GitHub/discovery/Project POST contracts remain in the
  [authorization](../../docs/development/github-authorization.md#local-api-and-state-ownership)
  and [registration](../../docs/development/repository-registration.md#protected-http-contract) guides.
  No general update/delete HTTP API, manual identity bypass or new permission scopes.
- GET `/health/credentials` is separately probed, sanitized authenticated-store readiness,
  not GitHub authorization. Probes run after admitted synchronous route validation
  and before database access; status/cancel/metadata remain local.
- GET `/health/live` is process-only; `/health/ready` checks PostgreSQL 17/exact
  Alembic head in a readonly scope. Both are no-store and expose no internal errors;
  neither establishes GitHub credential readiness.
- CLI resolves RuntimeSettings once, accepts `--port` and a narrow `--host`
  override, with native loopback default. Containers explicitly select 0.0.0.0;
  Compose publishes backend only on 127.0.0.1. One Uvicorn worker, no access/SQL
  parameter logs. Proxy-header processing is explicitly disabled regardless of
  ambient forwarding settings. Caddy strips caller headers, sets local Host and
  admits only the two safe health GETs; local Host/Origin/CSRF rules are unchanged.
  `--database` file selection is removed; no database is discovered or provisioned.

## File Index

| Path | Responsibility |
| --- | --- |
| `domain/`, `domain/github/`, `domain/errors/` | Native values/identities/permissions and application failure vocabulary. |
| `services/contracts/`, `services/models/` | Inward-owned capabilities and validated application representations. |
| `services/*service.py`, authorization/registration/discovery modules | CRUD and short multi-phase use-case sequencing. |
| `services/api/` | HTTP translation, protected boundary and explicit graph wiring. |
| `infrastructure/configuration.py`, `container_health.py` | Outer settings/secret-file bootstrap and bounded local readiness probe. |
| `infrastructure/database/models/` | Infrastructure-only declarative records. |
| `infrastructure/database/repositories/` | PostgreSQL SQL/mapping/constraint translation, no autonomous commits. |
| `infrastructure/database/sqlalchemy/` | Base/naming, lazy engine, Sessions and concrete transactions. |
| `infrastructure/adapters/github/` | GitHub provider and narrow OpenBao KV-v2/AppRole protected store, bounded private HTTPS helper. |
| `../../migrations/` | Alembic schema history and explicit external configuration. |

## Known Gaps / Future-State Notes

Single owner, one backend process/worker, loopback API. Process-local attempts,
CSRF/recovery and soft provider timing bounds remain. No joint database/vault
transaction, distributed idempotency, agent authentication, registry, messaging or
automatic handoffs. Local Docker/Compose and centralized protected retention are
implemented; sealed vaults leave metadata/database readiness usable. Caddy uses
its internal proxy plus the Owner-approved separate ingress bridge. The approved
external host/client binding and permanent vault/native GitHub workflow have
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

Use [development verification](../../docs/development/__ai__.md#verification-contract).
Actual disposable PostgreSQL tests prove storage/API/transaction behavior; provider
and credential fixtures assert no checked-out database connection during I/O.
Actual TLS OpenBao tests establish retention/policy/renewal and PG workflow separation. Record Windows and actual
Linux separately; synthetic native connectivity is not live GitHub acceptance.
