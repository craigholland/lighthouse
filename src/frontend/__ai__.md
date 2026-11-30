# Frontend Local Contract

## Last Verified (CI)

No CI workflow or result exists. Local tests, builds, native observations and
exact checked commits belong in the PR.

## Scope

`src/frontend/`: React presentation, typed HTTP client, Vite/Tailwind tooling,
frontend tests and the minimal Tauri shell. Python, SQLite and `_archive/` are
outside this boundary.

## Purpose

Provide the read-only Workspace and Project Explorer using React/TypeScript,
Tailwind CSS 4, Vite and Tauri 2. The sidebar persists during view transitions.

## Architectural Rules

- Use local React state. No router or global state framework is needed.
- Use only the two Project GET endpoints. Never import Python, access SQLite,
  duplicate business validation, discover databases or supply sample UI records.
- Render Project text as text, never raw HTML. Build external URLs from an
  HTTPS GitHub prefix and encoded path components. Browser links use
  `noopener noreferrer`; native links use the scoped opener plugin.
- Only the Project list scrolls; Add Project, Agents and Settings stay visible.
  Native buttons, current-page semantics, skip link and focus indicators support
  keyboard use. Selected Projects are indented and highlighted.
- Abort superseded requests and ignore late results. Failed storage is an error,
  never an empty list. Do not show old details under a new Project selection.
- Tauri owns the window and scoped external-link opening only. No Python startup,
  filesystem/database access, shell permission or remote IPC is provided. Keep
  CSP and explicit connection origins enabled.

## Allowed Dependencies

React/ReactDOM 19.3.1, Tauri API/opener, Tailwind 4.3.5, TypeScript 7.0.2,
Vite 8.4.0 and Tauri CLI 2.13.0 implement the approved stack. Vitest, Testing
Library and jsdom are development checks. Exact versions live in package.json;
package-lock.json and src-tauri/Cargo.lock pin resolution. The frontend needs
Node 24.13+; native Windows verification uses Rust 1.93, MSVC and WebView2.

## Public API / Key Exports

- `App`: local view and Project-list state; initially selects the first loaded
  Project unless the user already navigated elsewhere.
- `Workspace`: persistent, scrollable and keyboard-accessible navigation.
- `ProjectDetails`: fresh detail GET, fields, safe link and request states.
- `Placeholder`: Add Project, Agent Registry and Settings presentation only.
- `api/projects.ts`: typed Project JSON, list/get requests and safe error categories.

## File Index

| Path | Responsibility |
| --- | --- |
| `src/main.tsx`, `src/App.tsx` | React composition and view state. |
| `src/components/` | Navigation, status panels and vector icons. |
| `src/views/` | Project details and approved placeholders. |
| `src/api/projects.ts` | Typed, read-only HTTP client. |
| `src/styles.css` | Tailwind 4 styling and focus rules. |
| `src/**/*.test.ts*`, `src/test/` | Focused tests and test-owned fixtures. |
| `vite.config.ts` | Loopback proxy and Vitest configuration. |
| `src-tauri/` | Native shell, Rust lock, CSP, opener capability and icons. |

## Known Gaps / Future-State Notes

Add Project, Agent Registry and Settings have no forms or functionality yet.
No GitHub API, writes, orchestration, tray, installer, sidecar or auto-update is
implemented. Start Python separately. Default API/Vite ports are 8000/1420;
alternate ports require reconciling proxy, built-client URL, CORS and CSP.
Native verification is Windows-specific; production deployment is deferred.

## Cross-Folder Contracts

The [backend](../backend/__ai__.md) owns Project use cases and storage. GET
`/api/projects` and `/api/projects/{UUID}` return existing ProjectModel JSON.
Malformed UUIDs are 422, absent Projects 404, and invalid/unavailable storage
sanitized 503 errors. Network/proxy failures remain visible UI errors.

## Verification Contract

From `src/frontend/`: `npm ci`, `npm test`, and `npm run build` (includes
`tsc --noEmit`). From `src-tauri/`: `cargo check --locked`. Start the separate
API then `npm run tauri -- dev` for actual native inspection with test-owned
persisted data. Check ordinary window sizes, scrolling, focus, selection and
placeholders; tests alone do not prove a desktop window ran. See the
[development contract](../../docs/development/__ai__.md#verification-contract)
and [local workflow](../../docs/development/workspace-ui.md).
