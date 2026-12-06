# Lighthouse

Lighthouse is an in-development workspace for one human owner's independent AI
development agents. Its native desktop UI provides a Workspace accordion,
Projects, Project details and GitHub Repo Account registration. Add Project
discovers authorized repositories and registers a selected repository. Agents
can enroll through the separately configured native pilot; messaging and automatic handoffs are future work.

The current stack is React/TypeScript, Tailwind CSS 4, Vite, Tauri 2, FastAPI,
Python **3.15+** and **PostgreSQL 17**. SQLAlchemy 2.x and Psycopg 3 implement
persistence; Alembic alone owns schema evolution. Domain values remain native
dataclasses. Metadata GETs remain read-only; protected local POSTs own explicit
GitHub/account/Project workflows. Tokens stay outside the database and frontend.

## Agent Registry enrollment pilot

[MVP-01A / #96](https://github.com/craigholland/lighthouse/issues/96) establishes
native Machine/Node/Runtime identities and initial wire/build contracts. MVP-02A
adds registry/audit orchestration and native-only credential download contracts.
MVP-02B adds persistent registration and a protected native key save. See the
[native enrollment pilot](docs/development/agent_registry/mvp-02b-native-enrollment.md).
MVP-03A adds current-authority authentication, Session and readiness contracts.
The Node entry point remains an explicit error-only stub until MVP-03B composes
its adapters; saving a key does not authenticate a Runtime. Project defaults to
ACTIVE in the domain; MVP-02B supplies its
database backfill and MVP-06 its lifecycle operations. HTTP wire fields are unchanged.

The [updated specification](docs/development/agent_registry/agent-registry-nodes-communication-spec-v3.md)
records the approved independent Backend/Node containers, IPC/native gRPC,
initial ENABLED mode with checked readiness, Project soft deletion and exactly
PENDING/DELIVERED/READ. Implementation follows the paired capability Issues;
Compose/Redis and real integrations are subsequent work. See the
[contract checks](docs/development/__ai__.md#mvp-01a-contract-checks).

## Run locally

Follow the [Docker operator guide](docs/development/docker.md) and
[OpenBao guide](docs/development/openbao.md) for local db, migrate, backend and
openbao. Backend publication remains 127.0.0.1:8000. The
[Caddy LAN candidate](docs/development/caddy.md) adds certificate-authenticated,
health-only HTTPS. Owner-applied host configuration and a real Windows client
have passed health, route, direct-port, revocation and restart checks. The permanent
vault and native GitHub/account/Project workflow have also passed restart recovery.
See the [acceptance evidence and limits](docs/development/caddy-pass4-verification.md);
Craig retains final operational acceptance and merge authority.
Craig approved a separate ingress bridge after internal-only networking proved
unable to publish ports on Docker Engine 29. Machine bindings and PKI stay private.
The native desktop uses that same backend. OpenBao is persistent single-node Raft,
manual Shamir unseal and internal verified TLS, without high availability.

**The permanent Owner vault uses approved 3-of-5 Shamir shares with paper custody.**
Craig initialized it privately, verified recovery, and reported revocation of both
temporary root tokens. After a vault restart, manual unseal is still required;
Project/Repo Account metadata and DB readiness remain available while sealed.

Native Python uses the same centralized credential adapter, with protected CA and
AppRole files. There is no platform-store fallback. If developing Python natively,
prepare an isolated environment and provision PostgreSQL separately:

```powershell
py -3.15 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.lock
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m src.backend.services.api --port 8000
```

Load the database URL and TLS/AppRole file locations from protected operator
configuration first. Do not publish the vault to connect a second native backend.
See [provisioning](docs/development/postgresql.md#provisioning). Startup never
creates tables or selects another engine. Run one backend process/worker.

In another terminal, from `src/frontend/`:

```powershell
npm ci
npm run tauri -- dev
```

Tauri starts Vite at `127.0.0.1:1420`; start Python separately. Windows native
development needs Rust/MSVC Build Tools and WebView2. `npm run dev` serves the
same UI in a browser. See the [local workflow](docs/development/workspace-ui.md)
for ports, CSP, CORS and limitations. Stop both processes when finished.

## Development boundaries

Read [AGENTS.md](AGENTS.md), [Craig Architecture](docs/architecture/standards/README.md),
the [Lighthouse bindings](docs/architecture/lighthouse-bindings.md) and the nearest
local contract. PRs target `development`; Craig retains merge authority.

| Path | Responsibility |
| --- | --- |
| [src/backend/](src/backend/) | Native domain, application services/contracts/models, outer API composition and infrastructure; [contract](src/backend/__ai__.md). |
| [src/frontend/](src/frontend/) | React UI and Tauri shell; [contract](src/frontend/__ai__.md). |
| [migrations/](migrations/) | Reviewed Alembic schema history. |
| [tests/](tests/) | Domain/service fakes, actual PostgreSQL/API integration and actual TLS OpenBao tests. |
| [docs/development/](docs/development/) | Operator/developer guides and [verification contract](docs/development/__ai__.md#verification-contract). |

Services own short explicit transactions. Repositories share an injected Session
without committing independently. Preliminary reads end before provider/vault I/O;
final writes revalidate current metadata. Account creation and binding save commit
together; database/vault writes remain separate with guarded uncertain-outcome
recovery. Provider calls do not have hard end-to-end cancellation guarantees.

PostgreSQL/OpenBao and local Docker/Compose are implemented. The runtime lock
pins the existing dependency closure; OpenBao uses standard-library HTTPS.
`/health/live`, `/health/ready` and `/health/credentials` separately report process,
PG/head and protected-store capability; none proves current GitHub authorization.
Legacy persistence/platform-store implementations and direct tests are retired.
No legacy data migration is provided. Pass 4 has
[isolated, physical-client and permanent-deployment verification](docs/development/caddy-pass4-verification.md),
with their evidence limits recorded separately. No Agent identity or messaging
is supplied by machine certificates.
[_archive/](_archive/) is historical and must not be consulted for implementation.
