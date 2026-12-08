# Frontend Local Contract

## Last Verified (CI)

No CI workflow/result exists. Record actual commands, checked commits, synthetic
native observations and Owner-assisted live acceptance separately in the PR.

## Scope

`src/frontend/`: React presentation, typed native IPC clients, Vite/Tailwind, tests and
minimal Tauri shell. No direct database/provider-credential access or archived dependencies.

## Purpose

Present the Workspace accordion, read-only Project/account details, existing
GitHub account registration and functional Add Project workflow. Transport,
workflow state, presentation and application navigation have focused owners.

## Native contract boundary

Project and account workflows use named React -> Tauri IPC commands and the
native Rust gRPC client over verified local TLS to Backend. Those desktop HTTP
routes are retired. Rust handles native Owner authority and one-time credential
saves; React never receives the bearer, handles or private key bytes. The isolated
contract smoke checks generated bindings separately from the production client.

Tauri does not manage Docker, call Node/Redis/MCP directly or authenticate as a
Runtime. No new frontend capability or runtime dependency is needed.

MVP-02A's `src-tauri/src/credential_enrollment.rs` defines the native result
whitelist: Runtime UID, credential UID, basename and saved-awaiting-authentication
outcome. The isolated smoke compiles it; MVP-02B implements the actual IPC command,
serde mapping, authenticated gRPC and restrictive file save. Handles/private bytes
never enter React. A failed/uncertain save requires explicit revoke-and-replace.

MVP-04A's conversation_contracts.rs and api/communications.ts establish the typed
Owner role/conversation IPC whitelist and command names. MVP-04B implements the
Rust Backend client and React
surface. Keep complete prepared Message values for submission/explicit retry;
unknown outcomes never automatically prepare another UID. Only explicit viewing
marks Owner input READ. Runtime keys/tokens and direct Node access remain absent
from React. See specification 7.6 for authority, receipt and handoff boundaries.

## Architectural Rules

MVP-11's `desktop_contracts.rs` and `api/desktopContracts.ts` define the
consumed native desktop projections/commands in specification 7.13. The desktop
uses those commands without an HTTP fallback. NativeClient supports
explicit Endpoint and Request budgets; existing enrollment still uses 20 seconds.
Provider-backed desktop calls use 75 seconds without automatic mutation replay.
Use ALL-state exact-ID readback for an uncertain Save, even when workspace defaults
ACTIVE. Inactive records offer same-UID inspection/reactivation. Credentials and
native transport authority never enter React. Wire builds are not GUI acceptance.

- Use React local state/hooks; no global state framework or router. Render plain
  text, never untrusted HTML. Never duplicate backend eligibility/authorization,
  generate persistent identities, contact GitHub directly or fabricate account data.
- Projects/Agents/Settings permit one or zero expanded sections. Folding the
  current section preserves its view/draft without refetching. Nested account
  expansion is remembered. Hidden children leave accessibility/tab order. Lists
  scroll independently; keep Add/navigation reachable and preserve semantic buttons.
- App owns navigation and Workspace projections. Initial list completion selects
  the first Project only if the user stayed in overview. Superseded list reads
  cannot replace a registration refresh. Save admission pauses conflicting navigation.
- The App-lifetime Project hook owns typed account/discovery/submission state,
  one selected numeric repository identity, draft and recovery. Controllers mark
  request generations. Abort/invalidate superseded and abandoned results.
- Auto-select only one account; multiple require explicit choice. Metadata is not
  access evidence. Protected discovery supplies alphabetical public/private rows;
  registered radios stay visible/disabled with View Project when uid is known.
  Local case-insensitive name search makes no request or draft changes. Loading,
  empty, no matches, all registered and failures remain distinct.
- Initialize actual repository name/description without prettifying. Another
  repository/account resets incompatible text. Eligible same-ID refresh and search
  preserve edits; invalidated eligibility clears selection with an explanation.
- Save posts only account uid, repository decimal ID and required descriptive
  strings. Navigation/conflicting controls/Cancel are paused during admission.
  Confirmed output clears the draft, refreshes the actual list and selects uid.
  A list failure stays confirmed creation with GET-only Retry, never a second Save.
- Uncertain acknowledgements hold submission and reconcile actual stored Projects
  by numeric ID. Found rows are not attributed to this request. Failed/absent reads
  never silently resubmit; absence allows only explicit preparation of a new attempt
  with a warning that the earlier Save could finish. Uncertainty survives ordinary
  App navigation, not reload/process restart. Database uniqueness is authoritative.
- Before admission, Cancel/navigation discard ordinary drafts and invalidate
  reads. Cancel returns to Projects with heading-button focus. Late responses
  cannot repopulate abandoned state. Browser abort does not promise server rollback.
- Repo Account means a repository-owning individual/organization, possibly different
  from its authorizer. Preserve labels/login fallback, exact external ID display,
  cached navigation and fresh details. Existing device flow retains explicit owner
  selection/Save, expiry/cancel and lost-response recovery without broad restructuring.
- Metadata uses read-only IPC. Keep named commands, bounded requests, exact IDs
  and explicit mutation uncertainty. No provider secrets/browser storage or replay.
  External links use the scoped HTTPS GitHub opener.
- Tauri owns the window, named IPC transport and scoped opener. No Python startup, filesystem/database
  or shell capability. Preserve CSP, hosts, native permissions and explicit origins.

## Allowed Dependencies

Existing React/ReactDOM 19.3.1, Tauri API/opener, Tailwind 4.3.5, TypeScript 7.0.2,
Vite 8.4.0, Tauri CLI 2.13.0 and existing Vitest/Testing Library/jsdom. package.json
and lockfiles remain authoritative. Node 24.13+; native Windows needs Rust 1.93,
MSVC and WebView2. No dependency, packaging or permission expansion.

## Public API / Key Exports

- `App`: view/accordion, account navigation, Project list refresh, confirmed
  selection, feedback and focus; mounts the Project workflow for its lifetime.
- `useProjectRegistration`: typed lifecycle/draft/admission/uncertainty/recovery
  owner. `AddProject` renders state; `RepositoryChoices` owns search/radios/status.
- `Workspace`/`RepoAccountNavigation`: persistent accessible navigation, optionally
  disabled during Project Save, reconciliation and confirmed Workspace refresh.
- `ProjectDetails`: fresh native read, safe link, uid and associated account link; no
  association editing. `RepoAccountDetails`/`AuthorizationPanel` retain fresh
  metadata, default not-checked wording and explicit check/reconnect.
- `RepoAccountForm`: existing setup/device poll/cancel/candidate Save/recovery.
- The Projects, Repo Accounts, device flow and registration clients use named
  Tauri commands and preserve exact decimal external IDs, retained Project state
  and curated errors, including uncertain outcomes.
- `AgentRegistry`, `NodeSettings` and `ProjectConversation`: native enrollment,
  lifecycle/observation snapshots, Node mode and role-addressed conversation.
  Browser-only Agent/Settings previews remain placeholders.

## File Index

| Path | Responsibility |
| --- | --- |
| `src/App.tsx`, `src/main.tsx` | React composition, Workspace projection/navigation. |
| `src/hooks/useProjectRegistration.ts` | App-lifetime workflow/recovery state. |
| `src/views/AddProject.tsx` | Add Project screen presentation. |
| `src/views/AgentRegistry.tsx`, `src/views/NodeSettings.tsx` | Native Runtime enrollment/lifecycle, observation snapshots and Node controls. |
| `src/views/ProjectConversation.tsx`, `src/api/communications.ts` | Role administration, prepared Message submission/recovery and live history. |
| `src/components/RepositoryChoices.tsx` | Search, scrollable exact-ID radios/status. |
| `src/components/`, `src/views/` | Navigation, existing account/Project views and placeholders. |
| `src/api/desktopNative.ts` | Typed IPC failure projection. |
| `src/api/externalIdentity.ts` | Exact decimal and canonical UUID wire shapes. |
| `src/api/projectRegistration.ts` | Protected Project workflow transport. |
| `src/api/projects.ts`, `src/api/repoAccounts.ts`, `src/api/github.ts` | Existing metadata/device clients. |
| `src/styles.css` | Existing dark/teal styling, focus, scrolling/actions. |
| `src/**/*.test.ts*`, `src/test/` | Deterministic interaction/client fixtures. |
| `vite.config.ts`, `src-tauri/` | Existing tooling, locked Rust, CSP/opener. |

## Known Gaps / Future-State Notes

Live acceptance is separately Owner-assisted and recorded in the PR. Synthetic
evidence is not live proof. Request bounds/cancellation do not stop admitted server
work. Recovery and attempts are process-local, not durable idempotency. Start
Backend separately (native Python or Compose with the desktop overlay). Vite
serves development assets on 1420; Rust uses the configured loopback native port
(default 50051 with the Compose overlay) and protected local Owner bearer.
Backend HTTP 8000 is health-only, and Caddy is not a frontend transport.
Protected GitHub operations fail safely if the encrypted store is unavailable.

## Cross-Folder Contracts

The [backend](../backend/__ai__.md) owns authorization, eligibility, UUID generation
and storage. The [Project workflow API](../../docs/development/repository-registration.md#native-desktop-contract)
defines native requests and outcomes. Projects include retained lifecycle state.
Rust exposes external IDs as positive signed-64-bit decimal strings for React;
Python and PostgreSQL retain integers. UUIDs stay distinct,
without legacy aliases. The [Add Project guide](../../docs/development/add-project.md)
owns draft/Save/Cancel/recovery details. Schema is provisioned/evolved explicitly through
[Alembic](../../docs/development/postgresql.md#provisioning), never startup DDL.
PostgreSQL is the sole backend runtime store; the frontend has no database selector.

## Verification Contract

From `src/frontend/`: `npm ci`, `npm test`, `npm run build` (includes tsc),
`npm ls --depth=0`. From `src-tauri/`: `cargo check --locked`. Follow the
[development contract](../../docs/development/__ai__.md#verification-contract).
Use test-owned API/provider/store data. Test account selection, exact IDs,
ordering/search, draft preservation/invalidation, stale responses, cancellation,
keyboard/focus, duplicate and uncertain outcomes, and Workspace refresh failure.
Preserve prior Project/account/device tests. Native fixtures are labeled/isolated;
inspect ordinary/smaller sizes, scrolling, actions, focus and existing views.
Live discovery and each Owner-approved Save are separate acceptance, including
restart persistence and duplicate classification. Never expose credentials/session
secrets or claim unperformed checks. No CI/installer/production proof is implied.
