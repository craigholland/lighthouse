# Development Documentation Local Contract

## Last Verified (CI)

No CI workflow/result exists. Record actual local commands, checked commits,
versions, outcomes and native observations in the PR. Documentation and installed
tools alone do not establish a running application.

## Scope

`docs/development/`: current development guidance and approved implementation
boundaries. `_archive/` is historical and non-authoritative.

## Purpose

Keep guidance aligned with approved Lighthouse requirements and the active
[Craig Architecture standards](../architecture/standards/README.md).

## Architectural Rules

Distinguish approved requirements, implementation and deferred functionality.
Keep dependencies inward and ownership explicit. Contracts describe current
truth; verification/review history belongs in delivery records. Do not import
archived decisions, create unauthorized backlogs or begin successor features.

The [Lighthouse architectural bindings](../architecture/lighthouse-bindings.md)
record native-type/error/Protocol ownership, absolute Python imports and
Google-style production docstring requirements separately from current gaps.
Universal requirements live in the standards; exact Lighthouse directories and
the existing `src.backend` namespace are project bindings. Record identity standardization uses independent uid UUIDs in persistent records,
consistent foreign keys/models/API consumers and an explicit consolidated database
upgrade. Permanent repository association and descriptive-only updates remain. The [Project guide](projects.md) owns that contract and operator procedure.
Backend discovery and fresh protected Project registration are implemented in
[the backend](repository-registration.md) and consumed by the functional
[Add Project view](add-project.md). Live database upgrade/check/discovery require
explicit Owner authority, and each live Save requires Owner repository selection
and approval. Automated/native synthetic checks use isolated databases and stores.
Dependency changes and successor functionality remain outside scope.

## Allowed Dependencies

Link to active standards, root guidance and local contracts. This documentation
introduces no application dependency. Project metadata/lockfiles own approved
Python, frontend and native dependencies.

## Public API / Key Exports

The backend owns domain definitions, Project CRUD, Repo Account create/get/list,
shared SQLite persistence, four read-only metadata routes and protected local
GitHub authorization/account registration, repository discovery and verified
Project creation. The frontend owns
Workspace presentation, accordion navigation, persisted account list/details,
the GitHub account form, Add Project workflow and minimal Tauri shell. Their contracts describe
HTTP/error behavior and lifecycle. Stored metadata is not active authorization;
verified explicit registration retains credentials in the OS store. General write
APIs, messaging, registry and production deployment are not implemented.

## File Index

- [Root README](../../README.md): concise startup and source orientation.
- [Root instructions](../../AGENTS.md): authority and approved scope.
- [Architecture bindings](../architecture/lighthouse-bindings.md): Lighthouse
  paths/namespace, approved standards, observed gaps and remediation pass limits.
- [Workspace workflow](workspace-ui.md): versions, components, local ports,
  database configuration, security and native verification limits.
- [Database upgrade](database-upgrade.md): identity inventory, supported source graphs,
  backup/rollback, credential-reference preservation and deliberate operator action.
- [Project guide](projects.md): stable identity, permanent association, service/storage
  contracts, additive read output and explicit backup/replacement procedure.
- [Repository registration](repository-registration.md): authorized observation,
  fresh Save verification, protected endpoint/error contracts and lossless wire IDs.
- [Add Project](add-project.md): frontend ownership, selection/search/drafts,
  Save/Cancel, uncertainty and Workspace refresh/recovery.
- [Repo Account guidance](repo-accounts.md): identity, explicit schema provisioning,
  read-only account presentation, metadata/authorization distinction and limits.
- [GitHub authorization](github-authorization.md): manual App setup, device flow,
  OS credential retention, binding provisioning, protected endpoints and recovery.
- [Python metadata](../../pyproject.toml) and [development lock](../../requirements-dev.lock):
  direct Python requirements and reproducible development/test resolution.

## Known Gaps / Future-State Notes

Structural ownership, absolute imports and explicit production docstrings are
implemented. See the [remaining limits](../architecture/lighthouse-bindings.md#current-implementation-and-remaining-limits):
soft provider timing/cancellation,
cross-store/process recovery, strict read availability and platform/production limits. The PR delivery record holds detailed findings and qualitative
assessment; coverage and passing tests alone do not establish full readiness.

Settings shows persisted Repo Account metadata and a GitHub-only Add form; its
optional display label is a draft until explicit verified Save. App configuration
is required per deployment. The Owner confirmed live Repo Account registration
before Project Pass 1; mocked/native fixtures remain separate evidence. Functional
Add Project uses the approved backend; live acceptance and each Save remain
Owner-assisted and recorded in the PR. Agents, account editing/deletion,
Issues/PRs, messaging, automatic coordination, sidecars, installers, auto-updates
and production deployment await separate authorization. Native observations are
Windows-specific; local startup is two explicit processes, not orchestration.

## Cross-Folder Contracts

The [backend](../../src/backend/__ai__.md) and
[frontend](../../src/frontend/__ai__.md) own their source boundaries. The
[standards index](../architecture/standards/README.md) identifies adopted guidance.
Metadata GETs cannot modify the selected existing SQLite file. Verified registration
uses narrowly scoped writable existing-only connections and explicit transactions,
never automatic schema creation. No provider tokens belong in SQLite or the UI.

## Verification Contract

Python **3.15+** remains the permanent Owner-approved minimum. If unavailable,
report the prerequisite; never substitute Python 3.14 results or change globals.
From the repository root in an isolated environment:

```powershell
py -3.15 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.lock
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe -c "import sys,sqlite3,pydantic,fastapi,uvicorn; print(sys.version); print(sqlite3.sqlite_version,pydantic.__version__,fastapi.__version__,uvicorn.__version__); assert sys.version_info >= (3,15)"
.\.venv\Scripts\python.exe -W error::ResourceWarning -m unittest discover -s tests -p "test_*.py" -v
.\.venv\Scripts\python.exe -c "import tomllib; from pathlib import Path; p=tomllib.loads(Path('pyproject.toml').read_text())['project']; assert p['requires-python']=='>=3.15'; print(p)"
```

Pydantic 2.14.4 stays pinned; FastAPI/Uvicorn are the new HTTP runtime dependencies
and HTTPX2 is test-only. Add Project Pass 2 changes identity contracts, explicit
database upgrade, authorized discovery and protected creation without dependency
changes. The suite includes domain/mocked-service/SQLite tests
and actual API/temporary-database integration: missing/invalid files and schema,
empty data, IDs, readonly writes, no mutation, failure propagation and concurrent
same-thread open/use/close. It leaves no repository database artifacts.
WAL regressions compare database and sidecar bytes, including a committed
uncheckpointed change: return the correct data or a sanitized error, never create
sidecars or silently read a stale immutable main file. Invalid stored UUID types
are also exercised through real SQLite and HTTP.
Repo Account tests add strict input/domain translation, test-owned repository
interchangeability, real in-memory/file persistence, duplicate GitHub identity
rejection, exact numeric IDs, explicit repeatable provisioning preserving Projects,
and read-only account GET/error/concurrency/WAL behavior. Never provision a database
implicitly while viewing Settings or seed ordinary databases with fake accounts.
GitHub fixtures additionally cover device issuance/errors, interval/slow_down,
expiry/cancellation/late results, identity/installations/pagination, forged
candidates, duplicate/binding-only reconnect, protected storage failures and
partial-commit/refresh-generation races. API tests verify streamed request bounds,
Origin/session-CSRF, no secret/error echo and preserved metadata read-only routes.
Use test-owned stores/providers, never live credentials in automated fixtures.
Repository fixtures additionally cover complete installation-scoped pagination,
public/private/archive/owner policy, existing numeric identity across renames,
final elapsed gates and protected generation changes. Actual temporary SQLite/API
registration tests cover fresh eligibility, concurrent duplicate requests, rollback
of unsupported trigger writes, ambiguous committed acknowledgements, protected
POST routes and exact decimal-string identifiers through signed-64-bit maximum.

From `src/frontend/`:

```powershell
npm ci
npm test
npm run build
npm ls --depth=0
```

Build includes `tsc --noEmit`; Vite emits production assets. Vitest/Testing Library
checks navigation, selection, states, placeholders, keyboard interaction, plain
untrusted text and safe client/link behavior. Accordion tests additionally cover
one-or-zero expanded sections, nested visibility and tab order, main-view
transitions, no unnecessary Project reloads, form entry/Cancel focus, draft
discard, fixed GitHub provider and disabled Connect/Save when setup is unavailable.
Account tests cover real-shaped list/detail/loading/empty/error presentation,
label fallback, exact IDs beyond JavaScript's safe range, metadata-only wording,
request cancellation/retry and preserved navigation/form restrictions.
GitHub UI/client tests cover start/code/poll, pending/denied/expired/cancelled,
explicit candidate selection, saving/duplicates, setup/error/empty distinctions,
lost-response recovery, connection checks and no provider-secret rendering.
Project workflow fixtures add account/owner choices, exact IDs above 2**53 through
signed-64-bit maximum, local search, editable draft preservation and invalidation,
out-of-order/cancelled reads, paused Save navigation, known/uncertain failure
recovery, duplicate classification and successful creation with failed list refresh.
These checks do not prove native
startup or end-to-end connectivity.

From `src/frontend/src-tauri/`, run `cargo check --locked`. With the separate API
running against a test-owned database, run `npm run tauri -- dev` from the frontend
and inspect ordinary desktop sizes, long-list scrolling, focus and supported
views. For the accordion increment capture initial Projects, Settings with Repo
Account closed, Repo Account expanded/empty, Add Repo Account form, and Agents
after leaving Settings. Record screenshots and actual native observations, or explicitly report
missing MSVC/Rust/WebView2 prerequisites. Do not claim installers were verified.
For Repo Account inspection use a temporary database with explicitly labeled
synthetic records, capture actual persisted list/details and unconfigured form,
and verify metadata reads do not modify database bytes. Registration fixtures may
write only their temporary database/unique test-owned vault entries; verify
existing Project/account preservation, restart retention and cleanup. The ordinary preview database must not
be seeded or provisioned as a side effect of those checks.

Use `git diff --check`, `git diff --cached --check`, and committed PR check
`git diff --check origin/development...HEAD`. Check active Markdown links,
protected dependency/configuration/frontend blobs and archive tree identity;
do not consult or run archived content. Confirm clean worktree after commit.
Standards changes require explicit Owner authorization, as in the Pass 1 assignment.
Inspect every active Python import and domain dependency, including nested,
conditional, package and fixture imports. Verify centralized error/Protocol owners,
no relative imports, cycles or import-time resources, and meaningful Google-style
production docstrings. Manually assess semantics rather than just coverage.
Check active Markdown links/anchors and execute operator examples on isolated
fixtures. Run the consolidated upgrade CLI tests against all three supported temporary
schema graphs: backup, owner/Project identity and binding metadata preservation,
one-time binding UUIDs, constraints, rollback and safe repeated current-state use. Actual SQLite checks prove strict IDs, uniqueness, foreign
keys and permanent ordinary-save associations. Check frontend changes are confined
to Add Project and necessary existing transport/navigation compatibility; verify
dependency manifests and the archive tree remain unchanged without reading
archived content. Run full backend/frontend suites, TypeScript/Vite build, locked
Cargo and dependency checks. Record commands, versions, exact checked commit,
independent whole-change review findings and disposition in the PR. Automated and
synthetic checks use no real credentials. Live stopped-process upgrade, authorization
checks and discovery require explicit Owner authority; each Project Save requires
Owner selection/approval. Record actual live observations separately from fixtures.
There is no CI, configured Python linter/type checker, remote hosting or production
proof. Keep environment paths, credentials and local configuration outside Git.
