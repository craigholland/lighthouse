# Add Project workflow

Projects → **Add Project** registers one existing GitHub repository in the local
Workspace. It never creates or modifies a repository on GitHub. The repository
association is permanent; this view offers no Project editing, deletion or
reassignment. Existing Project details remain read-only.

## Account, discovery and selection

Register a Repo Account through Settings first. The form loads actual account
metadata, displays label with login fallback and distinguishes Individual from
Organization. One account is selected automatically; multiple accounts require an
explicit choice. The no-account state links to the existing Add Repo Account form.

Choosing an account invokes the protected backend discovery operation, which
verifies current GitHub authorization and may securely refresh credentials.
Metadata alone is not evidence of access. Missing/revoked authorization has a
navigation action to the account's existing authorization view; no alternative
credential or sign-in mechanism is introduced.

Results retain the backend's alphabetical ordering, include public/private
visibility and descriptions, and exclude archived repositories. Registered
repositories remain visible with disabled radio controls and a View Project action
when their Project uid is available. Search is case-insensitive against repository
names and makes no network request. Empty discovery, no search matches, all
registered, loading and failures are distinct states. Refresh explicitly obtains
new current observations; no background provider polling is introduced.

Selecting a repository copies its actual name and description (or empty text)
into editable descriptive fields. Names are not prettified. Search and unrelated
renders do not reset the draft. A different repository initializes a new draft;
a different account discards incompatible selection/text. Refresh preserves edited
text if the same numeric repository ID remains eligible, including a rename.
If it disappears or becomes registered, selection is cleared with an explanation.
No other repository is silently selected.

## Save, Cancel and recovery

Save requires successful discovery, an unregistered selected repository and a
nonblank name. Description is an explicitly supplied string and may be empty.
Only account uid, repository decimal ID, name and description are sent. The
backend reauthorizes, re-fetches eligibility, supplies the verified full name,
generates a local UUID and enforces uniqueness through the existing ProjectService
and database. Frontend validation supports interaction, not authorization.

During Save, repeated submission, conflicting form controls, Cancel and Workspace
navigation are disabled until the bounded request result is known. Aborting a
browser request cannot roll back an admitted server operation. No automatic Save
retry occurs. A successful persisted response clears the completed draft, refreshes
the actual Workspace list, expands Projects and selects the returned uid. Focus
moves to the Project detail region. If the list refresh fails, registration stays
confirmed; Retry Workspace refresh performs only a list GET, never another Save.

Before Save, Cancel discards text/selection, aborts or invalidates outstanding
requests, returns to Projects overview and restores focus to its heading button.
Ordinary navigation also discards unsaved drafts. Late account/discovery responses
cannot restore an abandoned form or replace a newer account's results. Folding
the current navigation section preserves the visible draft without another fetch.

Provider/connectivity failures retain editable metadata when safe. Rate limiting
shows the backend's retry hint; there is no automatic retry loop, and provider
backoff remains enforced by the backend. Duplicate Save refreshes discovery so the
existing Project can be opened. Archived/inaccessible Save rejection invalidates
the cached selection/collection until explicit Refresh; it does not select a
replacement or continue using known-stale eligibility.
Error, uncertain-result and confirmed-creation recovery panels receive focus so
their messages remain visible in the scrollable form at smaller window sizes.

Lost/invalid acknowledgements, uncertain storage and network failures during Save
hold the form in **Save outcome is uncertain**. Check registered Projects reads
actual storage by stable numeric repository ID without resubmitting. A found
Project can be opened; the UI does not claim this request created it. A failed read
leaves the hold intact. An empty read is only a point-in-time absence: the earlier
request might still finish. Only after that check may the user explicitly Prepare
a new attempt; this refreshes observations and retains descriptive text, with a
warning that a later Save may encounter a duplicate. It does not itself submit.
An uncertain attempt is retained through ordinary navigation in the running App;
returning to Add Project restores its recovery state.

This recovery state is process-local, not a durable idempotency ledger. Restart or
reload loses it; inspect stored Projects/current discovery before deliberately
saving again. Database uniqueness remains authoritative. No transaction across
GitHub, the protected credential store and SQLite, or hard server cancellation,
is claimed.

## Ownership and transport

- `api/localSession.ts`: the existing shared backend configuration, bounded
  protected transport and one in-memory CSRF cache. A session rejection clears
  the cache for the next explicit action; POSTs are never replayed automatically.
- `api/projectRegistration.ts`: exact wire validation and curated registration/
  discovery errors. `api/projects.ts` remains the owner of Project output parsing
  and metadata GETs. External IDs stay canonical decimal strings throughout.
- `hooks/useProjectRegistration.ts`: account/discovery lifecycle, selected numeric
  identity, editable draft, admission, uncertainty and recovery. It lives for the
  App lifetime so ordinary navigation cannot silently discard an uncertain Save.
- `views/AddProject.tsx` and `components/RepositoryChoices.tsx`: accessible form,
  search, radio choices and announcements using the existing dark/teal styling.
- `App.tsx`: Workspace list refresh, navigation, confirmed selection and focus.
  No sidebar entry is manufactured independently of a successful list read.

The [backend contract](repository-registration.md#protected-http-contract) defines
POST paths, payloads, statuses and numeric precision. Discovery and registration
reuse existing Origin, CSRF, JSON/body bounds and no-store protections. There are
no direct frontend GitHub calls or provider credentials in browser state/storage.
Metadata/recovery requests are also bounded and cancellable. UID relationships
remain distinct from external numeric identifiers; no legacy identity aliases.

## Setup and verification

Use the [documented database upgrade](database-upgrade.md#operator-procedure) when
the selected existing database has an older recognized complete schema. This is a
deliberate stopped-process, backup-first operation, never application startup.
Retain the same database path to preserve the protected credential namespace.
Use the [GitHub setup guide](github-authorization.md) and existing Repo Account
authorization; do not reconnect or expand installation access unnecessarily.

Follow the [verification contract](__ai__.md#verification-contract). Automated
fixtures cover account choices, exact large IDs, selection/search/drafts, stale
responses, cancellation, duplicate/eligibility failures, uncertain acknowledgement
reconciliation and confirmed creation with failed Workspace refresh. Existing
backend security/authorization/upgrade tests remain applicable. Native inspection
checks keyboard navigation, independent list scrolling, form actions and Workspace
integration at ordinary and smaller supported sizes.

Synthetic native verification uses an explicitly labeled isolated database and
test-owned provider/store. It is not live integration evidence. Controlled live
acceptance requires Owner authorization; the Owner selects each repository and
approves each Save. Then verify actual persistence, Workspace selection, restart,
registered-status exclusion and retained account authorization. Do not broaden
permissions or installation access for a missing repository. Exact observations,
commits, private backups and any pending acceptance belong in the PR delivery record.
