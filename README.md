# Lighthouse

Lighthouse is an in-development workspace for one human owner's independent AI
development agents. Its native desktop UI provides a Workspace accordion,
Projects, Project details and GitHub Repo Account registration. Add Project
discovers authorized repositories and registers a selected repository. Agents
can enroll, authenticate and communicate through the integration branch's manually
started Runtime adapters. Disposable engineering checks exercised the assembled
four-Runtime exchange and representative recovery. Craig retains final assembled
and ordinary deployment acceptance; automatic orchestration is future work.

The current stack is React/TypeScript, Tailwind CSS 4, Vite, Tauri 2, FastAPI,
Python **3.15+** and **PostgreSQL 17**. SQLAlchemy 2.x and Psycopg 3 implement
persistence; Alembic alone owns schema evolution. Domain values remain native
dataclasses. Desktop metadata reads and protected GitHub/account/Project
workflows use Tauri IPC and TLS native gRPC. Backend HTTP retains only health
routes. Tokens stay outside the database and frontend.

## Product Definition

The [CPO methodology](docs/core/product_definition/README.md) guides an Owner and a
Chief Product Officer through Opportunity, Product Vision, MVP Scope and a
Validation Plan. Start with the [operating guide](docs/core/product_definition/guide.md).
The [local tools](docs/core/product_definition/tools/README.md) validate records,
show decisions and refresh publication blocks without starting Lighthouse services.
Keep work for a specific Product in its own repository’s `docs/` directory.

## Agent Registry enrollment pilot

[MVP-01A / #96](https://github.com/craigholland/lighthouse/issues/96) establishes
native Machine/Node/Runtime identities and initial wire/build contracts. MVP-02A
adds registry/audit orchestration and native-only credential download contracts.
MVP-02B adds persistent registration and a protected native key save. See the
[native enrollment pilot](docs/development/agent_registry/mvp-02b-native-enrollment.md).
MVP-03 adds an independent Node pilot with Runtime authentication, Sessions and readiness.
See the [disposable Node guide](docs/development/agent_registry/mvp-03b-node-pilot.md).
Saving a key does not authenticate a Runtime. Project defaults to
ACTIVE in the domain; MVP-02B supplies its
database backfill and MVP-06 its lifecycle operations. Desktop metadata exposes the retained state through native IPC.

The [updated specification](docs/development/agent_registry/agent-registry-nodes-communication-spec-v3.md)
records the approved independent Backend/Node containers, IPC/native gRPC,
initial ENABLED mode with checked readiness, Project soft deletion and exactly
PENDING/DELIVERED/READ. Implementation follows the paired capability Issues.
Manually launched Codex, Claude Code and Dot adapters were exercised in the
[four-Runtime pilot](docs/development/agent_registry/mvp-04b-conversation-pilot.md#assembled-mvp-acceptance-mvp-12).
See the [contract checks](docs/development/__ai__.md#mvp-01a-contract-checks).

## Run locally

Follow the [Docker operator guide](docs/development/docker.md) and
[local credential guide](docs/development/credential-storage.md) for the MVP's
db, migrate and backend. The encrypted local store replaced OpenBao for the
MVP. A disposable native desktop check used synthetic GitHub with the actual
store and verified decryption after a Backend-only restart.
Backend health remains at 127.0.0.1:8000. The desktop requires the verified native listener described in the [Docker guide](docs/development/docker.md#native-desktop-transport-mvp-11). The
[Caddy LAN candidate](docs/development/caddy.md) adds certificate-authenticated,
health-only HTTPS. Owner-applied host configuration and a real Windows client
have passed health, route, direct-port, revocation and restart checks. Earlier
vault evidence is historical, not proof of the current store or live GitHub.
See the [acceptance evidence and limits](docs/development/caddy-pass4-verification.md);
Craig retains final operational acceptance and merge authority.
Craig approved a separate ingress bridge after internal-only networking proved
unable to publish ports on Docker Engine 29. Machine bindings and PKI stay private.
The native desktop uses that same backend. The selected MVP store encrypts GitHub
token pairs using the existing cryptography library, a Backend-only persistent
directory/volume and a separately provisioned protected installation key. Native
and container Backend share that adapter. Missing protection leaves metadata
usable and protected workflows unavailable. Existing Owner vault data remains
untouched; its [prior operating guide](docs/development/openbao.md) is historical
for this MVP and does not establish ordinary Owner deployment acceptance.

If developing Python natively,
prepare an isolated environment and provision PostgreSQL separately:

```powershell
py -3.15 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.lock
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m src.backend.services.api --port 8000
```

Load the database URL, credential directory and protected installation-key file
location from operator configuration first. Use a separate store for test fixtures.
See [provisioning](docs/development/postgresql.md#provisioning). Startup never
creates tables or selects another engine. Run one backend process/worker.

In another terminal, from `src/frontend/`:

```powershell
npm ci
npm run tauri -- dev
```

Tauri starts Vite at `127.0.0.1:1420`; start Python separately. Windows native
development needs Rust/MSVC Build Tools and WebView2. `npm run dev` serves the
development assets only; functional desktop operations require Tauri. See the [local workflow](docs/development/workspace-ui.md)
for the native listener, IPC, CSP and limitations. Stop both processes when finished.

## Development boundaries

Read [AGENTS.md](AGENTS.md), [Craig Architecture](docs/architecture/standards/README.md),
the [Lighthouse bindings](docs/architecture/lighthouse-bindings.md) and the nearest
local contract. PRs target `development`; Craig retains merge authority.

| Path | Responsibility |
| --- | --- |
| [src/backend/](src/backend/) | Native domain, application services/contracts/models, outer API composition and infrastructure; [contract](src/backend/__ai__.md). |
| [src/frontend/](src/frontend/) | React UI and Tauri shell; [contract](src/frontend/__ai__.md). |
| [migrations/](migrations/) | Reviewed Alembic schema history. |
| [tests/](tests/) | Domain/service fakes, actual PostgreSQL/API integration and protected local-store checks. |
| [docs/core/product_definition/](docs/core/product_definition/) | CPO guidance, schemas, templates, tools and worked examples. |
| [docs/development/](docs/development/) | Operator/developer guides and [verification contract](docs/development/__ai__.md#verification-contract). |

Services own short explicit transactions. Repositories share an injected Session
without committing independently. Preliminary reads end before provider/store I/O;
final writes revalidate current metadata. Account creation and binding save commit
together; database/credential-store writes remain separate with guarded uncertain-outcome
recovery. Provider calls do not have hard end-to-end cancellation guarantees.

PostgreSQL and local Docker/Compose are implemented. The local encrypted-store
handoff replaces the former vault dependency without a new runtime package.
The runtime lock pins the existing dependency closure.
`/health/live`, `/health/ready` and `/health/credentials` separately report process,
PG/head and protected-store capability; none proves current GitHub authorization.
Legacy persistence/platform-store implementations and direct tests are retired.
No legacy data migration is provided. Pass 4 has
[isolated, physical-client and permanent-deployment verification](docs/development/caddy-pass4-verification.md),
with their evidence limits recorded separately. No Agent identity or messaging
is supplied by machine certificates.
[_archive/](_archive/) is historical and must not be consulted for implementation.
