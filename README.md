# Lighthouse

Lighthouse is an in-development workspace for communication and coordination
between independent AI development agents. Its first desktop UI provides a
persistent Workspace sidebar, Projects from an existing SQLite database and a
Project details view. Projects, Agents and Settings form a collapsible Workspace
accordion. Add Project selects an authorized GitHub repository and registers it
locally; Agents remains a placeholder. Settings includes a Repo
Account overview, persisted repository-owner details and a GitHub device-authorization
form for explicitly registering one verified installation owner.

Project exploration and metadata GET routes remain read-only. GitHub registration
uses separately protected local operations, the existing RepoAccountService and
SQLite, with tokens retained in Windows Credential Manager. Stored metadata does
not establish authorization; connection checks are explicit and timestamped.
Agent Registry, messaging and automatic
orchestration remain unimplemented. The [Project foundation](docs/development/projects.md)
establishes permanent repository identity, descriptive-only updates and explicit
database upgrade. Persistent records use independent UUID keys named uid;
GitHub identities retain their external types. The
[Pass 2 backend](docs/development/repository-registration.md) adds authorized
repository discovery and fresh protected Project registration. The
[Add Project workflow](docs/development/add-project.md) adds account selection,
searchable repositories, editable descriptive text, guarded Save and recovery.
Live acceptance uses explicit Owner repository selection and approval per Save;
synthetic checks alone do not establish live acceptance.

## Run locally

The approved stack is React/TypeScript, Tailwind CSS 4, Vite, Tauri 2, FastAPI,
Python 3.15+ and SQLite. Windows native development needs Rust, MSVC C++ Build
Tools and WebView2. See the [local workflow](docs/development/workspace-ui.md)
for versions, security configuration and limitations.

From the repository root:

```powershell
py -3.15 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.lock
.\.venv\Scripts\python.exe -m src.backend.services.api --database "<absolute-path-to-existing-SQLite-file>" --port 8000
```

Replace the placeholder with an existing file containing the current Project and
Repo Account schemas. Older complete schema graphs require the deliberate
[backup/upgrade procedure](docs/development/database-upgrade.md#operator-procedure)
after reviewed code is merged; startup never migrates data. Partial/unknown schemas
need explicit operator investigation. For current-schema provisioning, follow the [schema provisioning procedure](docs/development/repo-accounts.md#explicit-schema-provisioning)
before reading accounts. This adds only the new table, with no seeded records.
To enable registration, also follow [GitHub App setup and authorization-table
provisioning](docs/development/github-authorization.md). Without that setup, Projects
with current schemas and stored account metadata remain usable; Connect GitHub
stays unavailable.
Lighthouse uses public client ID/slug configuration; no App secret or private key.
Keep paths and machine configuration outside tracked files. Missing, invalid or
uninitialized databases produce errors, never empty fallbacks or newly created
files/schema. The API binds only to `127.0.0.1`.
WAL-mode databases may be unavailable under strict non-modifying access; the
workflow explains this concrete limitation. The application does not convert them.

In another terminal, from `src/frontend/`:

```powershell
npm ci
npm run tauri -- dev
```

Tauri opens the desktop window and starts Vite at `127.0.0.1:1420`; it does not
start Python. `npm run dev` serves the same UI in a browser for frontend work.
The API defaults to port 8000. Alternate ports require matching the proxy,
built-client URL, CORS and CSP described in the workflow. Stop both commands
when finished; no startup registration is installed.

## Development boundaries

Python **3.15+** remains the Owner-approved minimum in [pyproject.toml](pyproject.toml).
Domain objects are independent of Pydantic/FastAPI. The future sentinel/null/value
convention does not add sentinels to current required fields or full updates.

Read [AGENTS.md](AGENTS.md), the
[Craig Architecture standards](docs/architecture/standards/README.md) and the
nearest local contract before changes. PRs target `development`; Craig retains
merge authority. Directory scaffolding grants no further functionality approval.

The [Lighthouse architectural bindings](docs/architecture/lighthouse-bindings.md)
separate reusable Craig Architecture requirements from this project's paths and
namespace. Reusable GitHub values now live in `domain/github/`, application errors
in `domain/errors/`, and Protocols in `services/contracts/`; active Python imports
are absolute. Service output models remain separate from pure domain values.
Google-style production docstrings cover the explicit Python implementation.
The architectural assessment distinguishes preserved foundations from current
operational limits: provider I/O has no hard end-to-end cancellation guarantee,
vault/SQLite recovery is not atomic, and live deployment evidence remains distinct
from synthetic verification. The Owner confirmed live Repo Account registration;
live operational checks remain separately authorized, with no manual credential
access or unnecessary reconnection.
Agent registration, assignments, permission enforcement and bidirectional handoffs
are still future work; the current application does not yet remove the human liaison.
Further implementation requires Owner direction.

| Path | Responsibility |
| --- | --- |
| [src/frontend/](src/frontend/) | React UI/Tauri shell; [contract](src/frontend/__ai__.md). |
| [src/backend/](src/backend/) | Domain, CRUD/storage, metadata GETs and protected GitHub registration; [contract](src/backend/__ai__.md). |
| [docs/development/](docs/development/) | Local workflow and [verification contract](docs/development/__ai__.md#verification-contract). |
| [config/](config/) | Reserved future application configuration. |
| [tests/](tests/) | Domain, service, real SQLite and API unittest checks. |

ProjectDB and RepoAccountDB own their SQL/mapping; SQLiteAdapter owns shared
connection/transaction mechanics and enables foreign keys before entering its
normal transaction model. Writable callers explicitly choose table initialization;
Project initialization requires the existing owner table and never migrates it. Read-only API requests skip initialization and own their connections
on one worker thread. [Repo Account guidance](docs/development/repo-accounts.md)
describes identity, provisioning, endpoints and current limits.
The [authorization guide](docs/development/github-authorization.md) describes device
flow, protected credentials, non-secret bindings, recovery and local write security.

No installer, Python sidecar/bundling, auto-update, remote hosting or production
deployment is included. [_archive/](_archive/) preserves historical material and
is not current implementation guidance.
