# Workspace and Project Explorer

Project exploration and metadata reads are read-only. Workspace navigation uses local React state and
Project and Repo Account data come from the selected existing SQLite file. Add
Project uses the [registration workflow](add-project.md); Agent Registry remains
a placeholder. Settings displays persisted Repo
Account metadata and a GitHub-only device-authorization/registration form.
Synthetic records belong only to tests and explicitly labeled local previews;
account fixtures use temporary databases. See the [Repo Account guide](repo-accounts.md)
for identity, explicit schema provisioning, API behavior and screenshots.
The [GitHub guide](github-authorization.md) covers App setup, credential protection,
binding provisioning and live-proof limitations. Registration/check views use
specific badges; the application is no longer labeled globally read-only.

## Workspace and Repo Account navigation

Initially Projects is expanded and the existing first-Project selection applies.
Only one top-level section can be open, or all may be closed. Opening a different
section navigates to its overview. Closing/reopening the current section preserves
the main view and does not reload Projects. The Project list scrolls independently.

Settings reveals Repo Account, whose expansion is independent and remembered.
Collapsed parents hide every nested control from display and keyboard focus.
Repo Account loads persisted records on first expansion, displaying a label or
login fallback and Add Repo Account. Loading, valid empty data and failures are
distinct; failures offer Retry. Account rows scroll independently and selecting
one fetches its current details. No names derive from Project repository strings.

A Repo Account means a GitHub individual/organization that owns repositories,
which may differ from the authorizing person. Stable numeric GitHub IDs identify
external accounts; mutable logins and optional labels are presentation metadata.
Stored metadata does not establish active GitHub authorization. Local UUID and
numeric GitHub ID have separate roles; the account guide describes the implemented
domain/service/storage/API boundaries.

Add Repo Account occupies the main pane. GitHub is fixed; only an optional local
display label is editable. Connect requires operator setup; Save requires verified
authorization and an explicit eligible owner selection. The backend owns GitHub
HTTP and credentials. The browser never receives a device/access/refresh token.
Cancel returns to the overview, discards the draft and restores navigation focus.
Navigating away also discards the draft; folding the sidebar alone keeps a visible
form draft. Candidate-loading failures are not empty installation results. Save
refreshes the list/selects persisted details; lost acknowledgements recover using
the same attempt/candidate. Existing metadata is preserved on explicit reconnect.

## Boundaries and lifecycle

Projects: React → typed HTTP client → FastAPI → ProjectService →
ProjectRepository Protocol → ProjectDB → SQLiteAdapter → SQLite. Repo Account
reads follow the same path through RepoAccountService/Protocol/DB and the shared
adapter. The registration service adds verified evidence/protected retention
before invoking existing internal creation through a separately guarded endpoint.

The API requires `--database`; there is no discovery, default database or mock
fallback. SQLite `mode=ro` prevents creation/writes; both repositories use
`initialize_schema=False` to prevent schema initialization. Each synchronous route
opens, uses and closes one adapter within its own worker thread. Existing
writable Project callers use the revised [Project identity/update contract](projects.md).
Foreign keys are enabled before entering the normal transaction model; no journal
change or automatic Project table replacement occurs.

Read-only connections also select connection-local EXCLUSIVE locking before the
first read. Normal WAL reads can create/write `-wal`/`-shm` files despite
`mode=ro`; this boundary must fail instead of causing those side effects. WAL
databases can therefore return 503 (observed on Windows SQLite 3.53.4), as can
lock contention. No immutable main-file fallback discards committed WAL content,
and the application never changes journal mode or checkpoints/converts a database.
The supported ordinary rollback-journal databases keep normal concurrent reads.

Metadata GET `/api/projects`, `/api/projects/{UUID}`, `/api/repo-accounts` and
`/api/repo-accounts/{UUID}` return ProjectModel or RepoAccountModel
JSON. Missing records are 404, malformed UUIDs 422, and unavailable
or invalid databases/records sanitized 503 errors without paths or traces. An
initialized table with no rows returns an empty list, distinct from failed storage.
Project output includes repo_account_uid and github_repository_id. New external
IDs use canonical decimal strings through signed-64-bit maximum in JSON; native
Python and SQLite retain integers. The [Add Project client](add-project.md) keeps
those strings exact through search, selection, Save and returned models. Preliminary
Project schemas need explicit [replacement](database-upgrade.md#operator-procedure).
These read safeguards are unchanged. New workflow routes use Origin/session-CSRF,
bounded JSON and existing-only writable connections with no initialization; see
the [endpoint/security contract](github-authorization.md#local-api-and-state-ownership).

## Dependencies and prerequisites

| Component | Selected/installed version |
| --- | --- |
| Python / SQLite | 3.15.1 / 3.53.4 |
| Pydantic / FastAPI / Uvicorn | 2.14.4 / 0.165.0 / 0.55.0 |
| HTTPX2, tests only | 2.16.2 |
| Node / npm | 24.13.0 / 11.8.0 |
| React / ReactDOM | 19.3.1 |
| TypeScript / Vite / React plugin | 7.0.2 / 8.4.0 / 6.3.0 |
| Tailwind / styling plugin | 4.3.5 |
| Tauri Rust core / CLI / JS API | 2.13.0 |
| Tauri opener Rust/JS plugin | 2.7.3 |
| Rust | 1.93.0, Windows MSVC |
| Vitest / jsdom | 5.1.2 / 29.1.1 |
| Testing Library React / user-event / jest-dom | 16.3.3 / 14.6.13 / 8.0.0 |

Windows needs MSVC C++ Build Tools, a Windows SDK and WebView2. The PR records
actual native observations and the checked commit; installed tools alone do not
prove startup. The frontend requires Node 24.13+; jsdom 29 supports that installed
version, while current newer jsdom releases need newer Node.

Direct Python dependencies live in pyproject.toml; requirements-dev.lock pins the
development/test resolution using pip, without a new manager/build backend.
Refresh only in a clean isolated environment after updating direct requirements.
Frontend package.json, package-lock.json and src-tauri/Cargo.lock own their direct
requirements and resolution. No dependency grants approval for deferred features.

## Local workflow and security

Use the [root README](../../README.md#run-locally) commands from their documented
directories. Start Python separately with the explicit existing database, then
`npm run tauri -- dev`. Stop both when done. No sidecar, installer, process
orchestration, background service or startup registration is introduced.

Vite dev/preview proxy `/api` to `http://127.0.0.1:8000`. Built desktop assets use
that same absolute API address. The backend CLI accepts `--port`, default 8000;
other ports require updating vite.config.ts, src/api/projects.ts and Tauri CSP.
Changing Vite's port also requires matching the FastAPI origin allowlist and
Tauri dev URL. No automatic port fallback or remote endpoint exists.

CSP remains enabled with same-origin scripts, no objects/frames and specific
loopback API/IPC connections, plus Vite's development websocket. The main-window
capability allows only HTTPS GitHub URLs through the opener plugin; no shell or
filesystem permission is granted. FastAPI allows explicit local hosts and
Vite/Tauri origins, without credentials or CORS wildcards. Project text is plain
React text; encoded repository path segments cannot select the protocol/host.

## Verification and limits

Follow the [verification contract](__ai__.md#verification-contract). Python tests
exercise the real API/service with temporary SQLite files. Focused UI/client
tests use controlled fixtures. Native visual verification separately uses
synthetic Projects actually persisted in a temporary database.
Regressions cover BLOB/null/invalid stored UUIDs and closed/active WAL databases,
comparing all database/sidecar bytes. A successful WAL read must include the
latest committed WAL content; otherwise it must fail honestly without side effects.

Inspect Project details, placeholders, accordion/form states, selected/focus states and long-list
scrolling at ordinary desktop sizes. Failed storage must remain an error.
Record screenshots, actual native startup, exact versions and checked commit in
the PR, or explicitly state a native prerequisite limitation. Production
packaging/deployment, Agent Registry, messaging and Project write UI/API remain
deferred. GitHub account registration/checking requires operator setup; its live
evidence is separate from these automated checks.

## Visual references

The earlier Part 2 [Repo Account captures](repo-accounts.md#verification-and-limits)
show actual persisted synthetic owners, exact numeric IDs, label fallback and
disabled registration. Native inspection is development-mode Windows evidence.

The earlier accordion/form captures below use 33 synthetic Projects stored in a temporary
database, and no registered Repo Accounts. Label text shown in the form is an
unsaved draft; Connect/Save are disabled. The temporary fixture was removed
after verification and the existing local three-project preview was restored
without modifying its database. The smaller window uses a private runtime size
override; startup configuration remains unchanged.

- [Initial Projects expanded](images/accordion-projects.jpg).
- [Settings expanded, Repo Account collapsed](images/accordion-settings-closed.jpg).
- [Repo Account expanded with truthful empty state](images/accordion-repo-account.jpg).
- [Add Repo Account form and disabled actions](images/accordion-add-repo-account.jpg).
- [Agents expanded after leaving Settings](images/accordion-agents.jpg).
- [Independent long Project list scrolling](images/accordion-long-projects.jpg).
- [1000 × 680 form, keyboard-scrolled to the actions](images/accordion-form-small.jpg).

The initial Project Explorer captures below use synthetic records persisted in a temporary test
database, not registered production projects. The Project content was unchanged
while navigating. The smaller-window check used a private Tauri window-size
override; committed startup defaults remain 1280 × 800.

- [Project details, 1280 × 800 content](images/workspace-project.jpg).
- [Long-list navigation and visible keyboard focus](images/workspace-navigation.jpg).
- [Project details, 1000 × 680 content](images/workspace-project-small.jpg).
- [Actual backend stopped: visible error and Retry](images/workspace-backend-unavailable.jpg).
