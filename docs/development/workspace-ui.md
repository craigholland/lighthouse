# Workspace and Project Explorer

The current UI is read-only. Workspace navigation uses local React state and
Project data comes from the selected existing SQLite file. Add Project, Agent
Registry and Settings are placeholders. Synthetic records belong only to tests
and the temporary database used for visual verification.

## Boundaries and lifecycle

React → typed HTTP client → FastAPI → unchanged ProjectService → unchanged
ProjectRepository Protocol → ProjectDB → SQLiteAdapter → SQLite.

The API requires `--database`; there is no discovery, default database or mock
fallback. SQLite `mode=ro` prevents creation/writes and ProjectDB's
`initialize_schema=False` prevents schema initialization. Each synchronous route
opens, uses and closes one adapter within its own worker thread. Existing
writable callers retain their defaults and CRUD behavior.

Read-only connections also select connection-local EXCLUSIVE locking before the
first read. Normal WAL reads can create/write `-wal`/`-shm` files despite
`mode=ro`; this boundary must fail instead of causing those side effects. WAL
databases can therefore return 503 (observed on Windows SQLite 3.53.4), as can
lock contention. No immutable main-file fallback discards committed WAL content,
and the application never changes journal mode or checkpoints/converts a database.
The supported ordinary rollback-journal databases keep normal concurrent reads.

Only GET `/api/projects` and `/api/projects/{UUID}` exist. Responses use existing
ProjectModel JSON. Missing Projects are 404, malformed UUIDs 422, and unavailable
or invalid databases/records sanitized 503 errors without paths or traces. An
initialized table with no rows returns an empty list, distinct from failed storage.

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

Inspect Project details, placeholders, selected/focus states and long-list
scrolling at ordinary desktop sizes. Failed storage must remain an error.
Record screenshots, actual native startup, exact versions and checked commit in
the PR, or explicitly state a native prerequisite limitation. Production
packaging/deployment, GitHub connections, Agent Registry, messaging and UI/API
writes remain deferred.

## Visual references

These native Tauri captures use synthetic records persisted in a temporary test
database, not registered production projects. The Project content was unchanged
while navigating. The smaller-window check used a private Tauri window-size
override; committed startup defaults remain 1280 × 800.

- [Project details, 1280 × 800 content](images/workspace-project.jpg).
- [Long-list navigation and visible keyboard focus](images/workspace-navigation.jpg).
- [Project details, 1000 × 680 content](images/workspace-project-small.jpg).
- [Actual backend stopped: visible error and Retry](images/workspace-backend-unavailable.jpg).
