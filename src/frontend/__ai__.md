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
Tailwind CSS 4, Vite and Tauri 2, plus persisted Repo Account list/details and the
GitHub authorization/registration form. The accordion sidebar persists during
view transitions. Projects and metadata reads stay read-only; the global badge
identifies account registration/check views separately.

## Architectural Rules

- Use local React state. No router or global state framework is needed.
- Use the four metadata GETs and narrowly defined local GitHub workflow endpoints.
  Never import Python, access SQLite,
  duplicate business validation, discover databases or supply sample UI records.
- Render Project text as text, never raw HTML. Build external URLs from an
  HTTPS GitHub prefix and encoded path components. Browser links use
  `noopener noreferrer`; native links use the scoped opener plugin.
- Project/account lists scroll independently; their Add actions and top-level
  navigation stay visible.
  Native buttons, current-page semantics, skip link and focus indicators support
  keyboard use. Selected Projects are indented and highlighted.
- Initially only Projects is expanded. At most one top-level section is expanded;
  an expanded heading can close all sections without changing the main view.
  Opening another section navigates to its overview. Repo Account expansion is
  independent and remembered; a collapsed parent hides all nested controls from
  display, accessibility and keyboard focus. Use semantic heading buttons with
  aria-expanded/aria-controls and aria-current only for the selected destination.
- Folding/unfolding navigation alone must not reload Project data. The existing
  initial selection, API client, details and error handling remain unchanged.
- Repo Account means a GitHub repository-owning individual or organization, not
  necessarily the authorizing person. The stored external identity is a stable
  numeric GitHub ID, distinct from local UUID, login and label. Stored metadata
  never implies active GitHub authorization or verified provider access.
- Load accounts on first nested expansion and retain the list for App lifetime;
  navigation folding alone does not refetch. Render labels with login fallback,
  real empty/loading/error states and explicit Retry. Selection fetches a fresh
  detail with both IDs, type and label/login. Never fabricate an account/status.
- The optional account label is component-local. Cancel or navigation away from
  the form discards it; folding its heading alone preserves the visible draft.
  Form entry focuses the label; Cancel returns focus to Repo Account navigation.
  Connect is disabled until setup is ready; Save requires unexpired authorization
  and an explicit eligible radio selection. Post only opaque candidate ID/label.
  Never manufacture identities, credentials or successful authorization.
- Keep provider tokens/device codes out of browser state and storage. CSRF stays
  in memory, with exact local origins, no-store requests and bounded operations.
  Render only official verified GitHub links through the existing opener scope.
- Poll only during a live pending attempt and stop on cancellation/navigation/
  expiry. Cancel known/late-returned backend IDs; report unconfirmed cancellation.
  Distinguish failed candidate loading from an actual empty installation result.
  Recover a lost completed Save through the same attempt/candidate result.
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
  Project unless the user already navigated elsewhere. Separately owns top-level
  expansion and nested Repo Account expansion; active section derives from view.
  Owns lazy account-list state and explicit retry; does not auto-select an account.
- `Workspace`: persistent accordion navigation with independently scrolling
  Projects and nested Settings → Repo Account list/Add action.
- `RepoAccountNavigation`: loading/error/empty/account rows, label fallback and
  selected destination semantics; owns the presentation list-state type.
- `ProjectDetails`: fresh detail GET, fields, safe link and request states.
- `Placeholder`: Add Project/Agent Registry placeholders and Settings overview.
- `RepoAccountOverview`: ownership terminology and real list/error/empty summary.
- `RepoAccountDetails`: fresh read-only account detail and metadata/authorization
  distinction; cancellation/retry preserve selection consistency.
- `RepoAccountForm`: setup, device code/URL/expiry, bounded poll/cancel, eligible
  owner selection, explicit Save, duplicate/reconnect and failure recovery.
- `AuthorizationPanel`: default not-checked status, explicit current check and
  reconnect navigation. No connection state is inferred from a metadata row.
- `api/projects.ts`: typed Project JSON, list/get requests and safe error categories.
- `api/repoAccounts.ts`: typed account list/get/error boundary. HTTP github_id
  stays a JSON integer; the client retains its original token as decimal display
  text to avoid precision loss. Engines without source context accept only safe
  integer values and reject larger IDs visibly; never round an identity.
- `api/github.ts`: typed local workflow, CSRF/session handling, safe official
  links, opaque selections and sanitized errors. Reuses exact integer parsing.

## File Index

| Path | Responsibility |
| --- | --- |
| `src/main.tsx`, `src/App.tsx` | React composition and view state. |
| `src/components/` | Navigation, status panels and vector icons. |
| `src/views/` | Details, placeholders, account registration and authorization checks. |
| `src/api/projects.ts` | Typed, read-only HTTP client. |
| `src/api/repoAccounts.ts` | Read-only account client and exact numeric ID display translation. |
| `src/api/github.ts` | Protected local GitHub workflow client; no provider credentials. |
| `src/styles.css` | Tailwind 4 styling and focus rules. |
| `src/**/*.test.ts*`, `src/test/` | Focused tests and test-owned fixtures. |
| `vite.config.ts` | Loopback proxy and Vitest configuration. |
| `src-tauri/` | Native shell, Rust lock, CSP, opener capability and icons. |

## Known Gaps / Future-State Notes

Add Project and Agent Registry remain placeholders. Repo Account records are
persisted and readable. GitHub device authorization/one-owner registration require
operator App/schema/Windows store setup. The Owner confirmed live account
registration before Project Pass 1; synthetic fixtures remain separate evidence.
User-facing repository discovery/Project creation,
account editing/deletion, orchestration, tray, installers, sidecars and auto-update
remain unimplemented. Start Python separately. Default API/Vite ports are 8000/1420;
alternate ports require reconciling proxy, built-client URL, CORS and CSP.
Native verification is Windows-specific; production deployment is deferred.

## Cross-Folder Contracts

The [backend](../backend/__ai__.md) owns Project/account use cases and storage. GET
`/api/projects` and `/api/projects/{UUID}` return the six-field ProjectModel JSON.
All six Project fields are represented: uid, repo_account_uid, name, description,
github_repository and github_repository_id. New external repository IDs arrive as
canonical positive signed-64-bit decimal strings and are validated/retained without
numeric conversion. Existing visible details/navigation are preserved. The
[backend registration contract](../../docs/development/repository-registration.md)
is implemented but has no frontend discovery or Save workflow until Pass 3.
Preliminary databases require explicit [replacement](../../docs/development/database-upgrade.md#operator-procedure)
after review/merge; startup never replaces data. GET
`/api/repo-accounts` and `/api/repo-accounts/{UUID}` return RepoAccountModel JSON.
Malformed UUIDs are 422, absent records 404, and invalid/unavailable storage
sanitized 503 errors. Network/proxy failures remain visible UI errors.
The [GitHub guide](../../docs/development/github-authorization.md#local-api-and-state-ownership)
owns exact workflow paths and security: Origin plus process CSRF for mutations,
trusted protected reads, bounded JSON and no provider secrets. Successful Save
refreshes the account list and selects returned persisted details. Duplicate Save
is explicit binding-only reconnection, preserving metadata.

## Verification Contract

From `src/frontend/`: `npm ci`, `npm test`, and `npm run build` (includes
`tsc --noEmit`). From `src-tauri/`: `cargo check --locked`. Start the separate
API then `npm run tauri -- dev` for actual native inspection with test-owned
persisted data. Check ordinary window sizes, scrolling, focus, selection and
placeholders, single-section/nested accordion states, hidden tab stops, local
draft/discard behavior and disabled form actions. Tests alone do not prove a
desktop window ran. See the
[development contract](../../docs/development/__ai__.md#verification-contract)
and [local workflow](../../docs/development/workspace-ui.md). Account checks cover
persisted-shaped lists/detail states, label fallback, exact IDs beyond JavaScript's
safe range, metadata-only wording and cancellation/retry. Native account fixtures
must be labeled synthetic and isolated in temporary databases.
GitHub tests use deterministic provider responses for start/poll/expiry/denial,
explicit selection, duplicate/no-installation behavior, recovery and no secret
rendering. Native test providers must be explicitly identified, never enabled by
a production fake-success switch. Live authorization needs separate Owner approval.
