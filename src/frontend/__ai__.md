# Frontend Local Contract

## Last Verified (CI)

No CI workflow/result exists. Record actual commands, checked commits, synthetic
native observations and Owner-assisted live acceptance separately in the PR.

## Scope

`src/frontend/`: React presentation, typed HTTP clients, Vite/Tailwind, tests and
minimal Tauri shell. No direct database/provider-credential access or archived dependencies.

## Purpose

Present the Workspace accordion, read-only Project/account details, existing
GitHub account registration and functional Add Project workflow. Transport,
workflow state, presentation and application navigation have focused owners.

## Architectural Rules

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
- React mounts the protected Workspace only after explicit packaged Windows Owner
  sign-in, discards it on lock and ignores stale results. Browser/Vite previews
  remain locked and do not proxy or contact the backend.
- The packaged Windows Tauri broker admits only the exact main HTTPS app origin
  and typed local operations. It holds the Owner bearer and CSRF metadata in
  Rust process memory and trusts only the operator-protected backend CA over
  verified numeric loopback HTTPS. No redirects, ambient proxy, HTTP fallback,
  implicit Save replay, arbitrary path, credential or shell passthrough.
- Administrative grant initiation and Save use native target confirmation and
  fresh platform verification before submitting the exact committed bytes.
  Ordinary metadata reads, polling and discovery do not silently renew idle
  activity. Retain bounded cancellation and no automatic POST replay.
- The scoped external opener still accepts only known encoded HTTPS GitHub
  links; it is not an HTTP client and never receives local credentials.

## Allowed Dependencies

Existing React/ReactDOM 19.3.1, Tauri API/opener, Tailwind 4.3.5, TypeScript 7.0.2,
Vite 8.4.0, Tauri CLI 2.13.0 and existing Vitest/Testing Library/jsdom. package.json
and lockfiles remain authoritative. Node 24.13+; native Windows needs Rust 1.93,
MSVC and WebView2. Rust pins the narrowly featured Reqwest and Windows bindings
and their reviewed locked dependencies. No extra runtime process or arbitrary
permission expansion.

## Public API / Key Exports

- `App`: view/accordion, account navigation, Project list refresh, confirmed
  selection, feedback and focus; mounts the Project workflow for its lifetime.
- `useProjectRegistration`: typed lifecycle/draft/admission/uncertainty/recovery
  owner. `AddProject` renders state; `RepositoryChoices` owns search/radios/status.
- `Workspace`/`RepoAccountNavigation`: persistent accessible navigation, optionally
  disabled during Project Save, reconciliation and confirmed Workspace refresh.
- `ProjectDetails`: fresh GET, safe link, uid and associated account link; no
  association editing. `RepoAccountDetails`/`AuthorizationPanel` retain fresh
  metadata, default not-checked wording and explicit check/reconnect.
- `RepoAccountForm`: existing setup/device poll/cancel/candidate Save/recovery.
- `api/projects.ts`: six-field parsing and bounded list/get. `api/repoAccounts.ts`
  preserves the numeric-token account-ID parser; unsafe IDs are never rounded.
- `api/projectRegistration.ts`: protected discovery/Save, exact wire/association
  validation and curated errors. `api/github.ts` keeps device-flow translation
  using the shared session; it is not another CSRF/credential mechanism.
- `RegistryView`: Agents, nested Runtimes, Machines, and historical associations under Agents.
  Runtime and Machine panes show bounded Pass 3 authority evidence. A current
  authenticated Session does not establish availability or work readiness.
  Administrative steps still require the existing typed native confirmation; an
  external fresh TLS rejection is an Owner observation, not an app-run check.
- Pass 4 Registry panes show Connection, Connector Health, Context Availability,
  Operation and Owner Participation as separate facts. `api/runtimeStatus.ts`
  translates bounded backend projections; `RuntimePresencePane` expires cached
  sample and lease state conservatively and never promotes old evidence to current.
  `CapabilityForms` uses typed native confirmation for exact manifest/evidence
  targets. A lost response is reconciled with the scoped public receipt, never
  by resubmitting. Capabilities and mode do not confer roles or permissions.
- `Placeholder`: Settings overview only; Add Project is functional.

## File Index

| Path | Responsibility |
| --- | --- |
| `src/App.tsx`, `src/main.tsx` | React composition, Workspace projection/navigation. |
| `src/hooks/useProjectRegistration.ts` | App-lifetime workflow/recovery state. |
| `src/views/AddProject.tsx` | Add Project screen presentation. |
| `src/components/RepositoryChoices.tsx` | Search, scrollable exact-ID radios/status. |
| `src/components/`, `src/views/` | Navigation, existing account/Project views and placeholders. |
| `src/api/localSession.ts`, `src/api/nativeTransport.ts` | Typed, bounded native requests and curated errors. |
| `src/api/runtimeTrust.ts`, `src/views/*TrustPane.tsx` | Public Runtime evidence and exact native actions, with no credential retrieval or HTTP fallback. |
| `src/OwnerGate.tsx`, `src-tauri/src/owner_*.rs` | Owner sign-in gate, native-only Session and verified local transport. |
| `src/api/externalIdentity.ts` | Exact decimal and canonical UUID wire shapes. |
| `src/api/projectRegistration.ts` | Protected Project workflow transport. |
| `src/api/projects.ts`, `src/api/repoAccounts.ts`, `src/api/github.ts` | Existing metadata/device clients. |
| `src/styles.css` | Existing dark/teal styling, focus, scrolling/actions. |
| `src/**/*.test.ts*`, `src/test/` | Deterministic interaction/client fixtures. |
| `vite.config.ts`, `src-tauri/` | Existing tooling, locked Rust, CSP/opener. |

## Known Gaps / Future-State Notes

Live acceptance is separately Owner-assisted and recorded in the PR. Synthetic
evidence is not live proof. Request bounds/cancellation do not stop admitted server
work. Recovery/CSRF/attempts are process-local, not durable idempotency or agent
authentication. Registry metadata and finite native Owner controls do not imply
Agent control, real context acceptance or production activation. Messaging,
orchestration, tray, installers, sidecars and auto-update remain absent. Native
evidence is Windows-specific. Start the API separately (native Python or the local Compose backend); ports
remain 8000/1420. Protected GitHub operations use OpenBao; while sealed they fail safely;
metadata/Add Project navigation retain their existing transport and security.
The Caddy LAN candidate is health-only and is not a frontend transport. The
native broker uses HTTPS on exactly 127.0.0.1:8000. It reads the public backend
CA from the operator-protected Lighthouse Owner control directory under the
system ProgramData known folder. Do not place private keys there for the UI or
make that trust directory writable to the ordinary application user.

## Cross-Folder Contracts

The [backend](../backend/__ai__.md) owns authorization, eligibility, UUID generation
and storage. The [Project workflow API](../../docs/development/repository-registration.md#protected-http-contract)
defines POST payload/status contracts. Project JSON includes uid, repo_account_uid,
github_repository_id, github_repository, name and description. New external IDs are
positive signed-64-bit decimal strings in JSON, Python integers/PostgreSQL BIGINT internally.
Account github_id retains its exact numeric-token parser. UUIDs stay distinct,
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
