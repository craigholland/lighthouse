# Lighthouse

Lighthouse is an in-development workspace for one human owner's independent AI
development agents. Its native desktop UI provides a Workspace accordion,
Projects, Project details and GitHub Repo Account registration. Add Project
discovers authorized repositories and registers a selected repository. Agents
remains a placeholder; messaging and automatic handoffs are future work.

The current stack is React/TypeScript, Tailwind CSS 4, Vite, Tauri 2, FastAPI,
Python **3.15+** and **PostgreSQL 17**. SQLAlchemy 2.x and Psycopg 3 implement
persistence; Alembic alone owns schema evolution. Domain values remain native
dataclasses. Metadata GETs remain read-only; protected local POSTs own explicit
GitHub/account/Project workflows. Tokens stay outside the database and frontend.

## Run locally

For coordinated local Docker Engine deployment, follow the
[Docker operator guide](docs/development/docker.md): versioned backend/PostgreSQL
images, private file secrets, named storage, healthy-db → Alembic → backend startup.
Only the backend is published at 127.0.0.1:8000. Use compose.dev.yaml explicitly
for source-mounted development. GitHub credential operations in the Linux backend
remain unavailable until Pass 3; metadata works independently.

The alternative native Windows backend retains Windows Credential Manager. Start
only one backend on port 8000. From the repository root, create its isolated Python environment:

```powershell
py -3.15 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.lock
```

An operator must separately provision PostgreSQL 17 database `lighthousedb` and
load `LIGHTHOUSE_DATABASE_URL` into protected process configuration. Use the
`postgresql+psycopg` URL scheme. Never commit or print a real URL/password.
Follow [PostgreSQL provisioning](docs/development/postgresql.md#provisioning)
to apply the reviewed schema before starting the API:

```powershell
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m src.backend.services.api --port 8000
```

Startup does not create databases/tables, migrate or fall back to SQLite. Missing
storage or a mismatched schema revision produces a visible storage failure.
Use one API process/worker, bound to `127.0.0.1`. For GitHub registration, follow
[App setup](docs/development/github-authorization.md#operator-setup), including a
stable private `LIGHTHOUSE_CREDENTIAL_NAMESPACE` independent of the database URL.
The Windows Credential Manager implementation is retained for native Windows;
Linux tests use test-owned stores. OpenBao is deferred to Pass 3.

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
| [tests/](tests/) | Domain/service fakes, actual PostgreSQL/API integration and retained legacy SQLite tests. |
| [docs/development/](docs/development/) | Operator/developer guides and [verification contract](docs/development/__ai__.md#verification-contract). |

Services own short explicit transactions. Repositories share an injected Session
without committing independently. Preliminary reads end before provider/vault I/O;
final writes revalidate current metadata. Account creation and binding save commit
together; database/vault writes remain separate with guarded uncertain-outcome
recovery. Provider calls do not have hard end-to-end cancellation guarantees.

PostgreSQL persistence and local Docker/Compose deployment are implemented.
requirements-runtime.lock pins the production dependency closure; requirements-dev.lock
adds the approved test dependencies. Health endpoints distinguish process liveness
from database/head readiness, without claiming GitHub credential health.
Credential replacement/SQLite source retirement belong to Pass 3, and distributed
authentication/deployment to Pass 4. Existing SQLite sources remain only for direct
legacy tests, without an active runtime selection. No legacy data migration is
provided. [_archive/](_archive/) is historical and is not implementation guidance.
