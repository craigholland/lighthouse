# GitHub authorization and Repo Account registration

Lighthouse uses a GitHub App's device authorization flow. The authorizing GitHub
user and the repository-owning account are separate identities. A user authorizes
access, selects one installation owner, and explicitly saves that owner. No
account login, numeric ID or type is manually entered in the UI. Authorization
does not automatically register all installations or grant repository access.

## Operator setup

Create a separate Lighthouse GitHub App manually. Keep the Codex and Dot Apps
and their credentials separate. Lighthouse does not create Apps, install them,
change permissions, or require an App private key or client secret.

1. Follow GitHub's [App registration instructions](https://docs.github.com/en/apps/creating-github-apps/registering-a-github-app/registering-a-github-app).
   Choose a public App available for installation on the intended personal and
   organization accounts. Public App metadata must be readable through
   GET `/apps/{app_slug}` so Lighthouse can verify its slug, client ID and App ID.
2. Enable **Device flow** in the App's settings. Keep expiring user access tokens
   enabled. Lighthouse also requests `offline_access` to require expiring tokens.
3. Use only repository **Metadata: read** (GitHub's baseline metadata access).
   No additional account/user permissions or webhook subscriptions are needed
   for this increment. Do not request Issues, Pull Requests, Contents write,
   Administration or other unnecessary permissions. Backend repository discovery
   uses this same Metadata access; repository mutation is not implemented.
4. Copy the public **client ID** and URL-friendly **App slug** from the same App.
   The client ID is not the numeric App ID. Set these only in the backend's local
   environment, never in tracked deployment values:

   ```powershell
   $env:LIGHTHOUSE_GITHUB_APP_CLIENT_ID = "<public-client-id>"
   $env:LIGHTHOUSE_GITHUB_APP_SLUG = "<app-slug>"
   ```

5. Provision the selected PostgreSQL database using the Alembic procedure
   below. Set a stable private `LIGHTHOUSE_CREDENTIAL_NAMESPACE` separately from
   the database URL/password; retain it across database endpoint/password changes. Start the Python API and Tauri with the [normal local commands](../../README.md#run-locally).
   Run the backend as the Windows user whose Credential Manager will own the
   credentials. There is no plaintext fallback or alternate-platform store yet. The Linux
Compose backend therefore reports protected credential operations unavailable
while metadata and database readiness continue to work; live container GitHub
authorization waits for OpenBao in Pass 3.
6. In Add Repo Account, click Connect GitHub and complete the displayed code at
   `https://github.com/login/device` in the system browser. Lighthouse verifies
   the actual GitHub user, then paginates accessible App installations.
7. If none are accessible, use the explicit installation-page link for the
   verified App. On GitHub, choose the intended owner and repositories; an
   organization may require its owner's approval or an active SAML session.
   Lighthouse does not install automatically. Refresh eligible accounts or
   reconnect if the short-lived attempt expires.
8. Explicitly select one eligible owner and Save Account. The account list
   refreshes and selects its persisted detail. Already-registered owners are
   identified; Save explicitly replaces their authorization binding while
   preserving existing login/type/label metadata. View existing account performs
   no registration. A contradictory stored account type is rejected for an
   explicit metadata correction rather than silently changed.

GitHub App configuration belongs to each local deployment. The Owner confirmed
live device authorization, explicit account Save, restart retention and an explicit
post-restart check on 2026-11-30. That bounded operational result does not turn
synthetic-provider tests into live evidence or authorize further credential exercises.

## Explicit authorization schema provisioning

Alembic [provisioning](postgresql.md#provisioning) creates the three approved
application tables together. Do not initialize individual tables from API/service
code. Startup, reads and registration never run migrations or fall back to SQLite.
Each request owns an explicit Session and short service transaction scopes.
Database reads finish before GitHub/protected-store I/O; final mutations revalidate
current state. Read-only metadata endpoints remain PostgreSQL READ ONLY.



`repo_account_authorizations` contains:

| Field | Meaning |
| --- | --- |
| `uid` | Independent immutable binding-record UUID, retained across reconnect and refresh. |
| `repo_account_uid` | Unique local Repo Account relationship, one binding per account. |
| `github_user_id` | Verified authorizing user's stable numeric ID. |
| `github_app_id`, `client_id` | Verified App identity; client ID is public. |
| `installation_id` | Verified installation permitting owner access. |
| `credential_key` | Opaque UUID reference within the explicitly configured protected-store namespace. |
| `authorized_at` | Time the registration evidence was checked; not permanent connection health. |
| `refresh_state` | `ready`, `refreshing`, or `attention`; coordinates safe token rotation. |

No device code, access token or refresh token is stored in PostgreSQL, RepoAccount
metadata or public Pydantic/API responses. Backend-only native authorization
values in `domain/github/authorization.py` carry temporary/protected credentials;
their secret fields retain `repr=False` and must never be logged or exposed through
generic serialization. Local record identities use uid UUIDs and repo_account_uid
relationships; externally assigned provider identities retain their semantic names.
PostgreSQL enforces the existing binding/owner foreign key; see [Project persistence](projects.md#current-schema-and-foreign-keys).

## Credential retention, rotation and recovery

The small Windows adapter calls Credential Manager's generic credential API
through standard-library ctypes. It accesses only Lighthouse targets containing
a hash of the explicitly configured stable namespace plus a validated opaque UUID. It does
not enumerate or reuse unrelated credentials. Entries persist under the current
Windows user using the OS-protected store. Changing the database endpoint/password does not change that namespace. Changing
namespace or Windows profile may require reconnection; database rows do not carry
credentials. No protected entry or namespace is migrated automatically.

Save checks fresh user and installation evidence, writes a new credential entry
and verifies readback before using RepoAccountService to create/reuse metadata
and commit the binding. Duplicate GitHub IDs never overwrite metadata. On
reconnection, a fresh credential reference is committed before the old entry is
deleted. Cleanup failure is reported explicitly; the new binding remains valid.

New metadata and binding now commit atomically. An intermediate failure rolls
back both; reconnect keeps existing account fields and binding uid. Protected
retention precedes the database transaction. Binding commit acknowledgement
failures are reconciled by exact reference readback in a fresh scope before
declaring success or deleting the new key. If unreadable/unknown, retain the entry
and freeze the attempt; it cannot bind the same pair to another owner. Only after
confirmed commit may an obsolete reference be deleted. Cleanup failure is reported.
No database/vault atomic commit, broad credential deletion or remote revocation
is claimed. Use a fresh authorization after an unresolved attempt.



Stored rows default to **Authorization not checked**. Check authorization makes
a current provider check, verifying App/client, authorizing user, installation
and owner identities together. A successful check is timestamped. Missing or
revoked credentials, changed access, expired refresh tokens or uncertain rotation
require attention/reconnection. GitHub outages/rate limits report unavailable;
metadata remains readable and is not relabeled as connected.

Expired device-issued user tokens are refreshed without a client secret using
GitHub's documented device-token refresh exception. A committed per-binding
refresh claim serializes processes. The winner re-reads the protected pair to
avoid submitting a generation another process already rotated. New tokens must
be securely retained before the claim returns to ready. Completion compares the
same credential reference/state, so a late check cannot overwrite reconnection.
Interrupted/uncertain rotation requires reconnection instead of blind reuse.

Cancel stops/discards the local attempt; it does not revoke a GitHub grant.
You can manage/revoke Lighthouse in [GitHub application settings](https://github.com/settings/applications).
Provider revocation is detected on a subsequent check and requires reconnection.
Cancel/navigation discards the local draft, cancels any known backend attempt,
and cancels a late returned startup ID without rendering it. A lost startup
transport relies on server expiry; the UI reports unconfirmed cancellation.
Once an explicit Save is committing, Cancel cannot promise to undo its writes
and is disabled until the outcome is known. Lost Save responses recover through
the same consumed attempt/candidate result, without another registration.

## Local API and state ownership

New operations are local to the configured loopback API:

| Method/path | Purpose |
| --- | --- |
| GET `/api/github/configuration` | Public readiness and session CSRF bootstrap. |
| POST `/api/github/authorizations` | Start a short-lived device attempt. |
| GET `/api/github/authorizations/{attempt}` | Non-secret status. |
| POST `/api/github/authorizations/{attempt}/poll` | One interval-checked exchange/verification step. |
| POST `/api/github/authorizations/{attempt}/cancel` | Discard temporary state. |
| GET `/api/github/authorizations/{attempt}/candidates` | Current verified candidate generation. |
| POST `/api/github/authorizations/{attempt}/candidates/refresh` | Explicit provider refresh, invalidating previous candidates. |
| POST `/api/github/authorizations/{attempt}/registration` | One opaque candidate ID and optional label only. |
| POST `/api/repo-accounts/{UUID}/authorization/check` | Explicit current check/secure refresh if needed. |
| POST `/api/repo-accounts/{UUID}/repositories` | Current owner-scoped eligible repository observations; may refresh credentials. |
| POST `/api/projects` | Fresh verified repository registration through ProjectService. |

The host allowlist and exact existing Vite/Tauri origins remain. Every protected
read/provider-changing action requires the process CSRF header. Mutations also
require an exact allowed Origin, JSON and a streamed-body limit of 4096 bytes.
Same-origin browser GETs may use browser-controlled Sec-Fetch-Site evidence plus
CSRF when Origin is absent. Bootstrap is available only to those trusted clients.
Trusted-origin rejection responses remain readable through narrowly scoped CORS.
Authorization responses are no-store and never contain provider secrets, paths,
raw exceptions or echoed invalid request bodies.

The frontend keeps CSRF only in memory. It receives the user verification code,
official URL, expiry, non-secret status and opaque candidates; never a device
code or token. Local requests have time bounds and cancellation has a shorter
bound. The backend owns unpredictable attempt/candidate IDs, at most 16 attempts,
expiry, interval/slow_down enforcement, one-use selection and temporary tokens.
One-shot expiry timers clear secrets; no permanent network polling worker exists.
Polling/discovery errors are distinct from successful empty installation results.

Cancellation clears retained attempt state and rejects late evidence; it cannot
interrupt a provider call already running on a worker. Provider requests use
socket timeouts, response/page caps and nominal 45-second elapsed budgets.
Installation discovery retains its older before-page checks; repository discovery
additionally checks after the final response and complete application classification.
These cannot interrupt blocking I/O or establish hard execution deadlines.
Metadata and binding commit together. Protected tokens persist separately; there
is no joint database/vault atomic commit or automatic crash reconciliation. In-flight attempts, replay results and CSRF are process-local
and provide no restart/multi-worker continuity. Stronger timing, durable coordination
or automatic recovery needs separately authorized work.

GitHub HTTP/translation and protected storage live in infrastructure. Narrow
ports and registration policy live with services; FastAPI composes request-owned
PostgreSQL capabilities and translates transport. No generic OAuth, identity or credential framework
is introduced. HTTP calls use fixed HTTPS hosts, no redirects, bounded response
size/time, paginated installations and explicit rate-limit backoff. Candidate
owners come only from accessible installations for the verified App; foreign or
suspended installations are excluded. `AccountAuthorizationService` owns reusable
current access and guarded refresh; `RepoAccountRegistrationService` receives its
device-attempt service and protected store explicitly. No service is a provider/
credential container. The [repository registration guide](repository-registration.md)
documents observation/Save operations and lossless external-ID transport.

## Verification and evidence limits

Run the [full existing verification contract](__ai__.md#verification-contract).
Automated tests use deterministic provider/clock fixtures, test-owned credential
stores and real disposable PostgreSQL/API integration. They cover device errors,
interval/expiry/cancellation, discovery pagination, identity consistency, forged
or expired candidates, duplicate/reconnection policy, partial writes/unknown
acknowledgements, rotation races, protected endpoint security and existing Project
regressions. UI tests cover real workflow states, explicit selection, recovery,
disabled setup states, no secret rendering and list/detail navigation.

Native evidence and exact counts/versions/commit belong in the PR. Any synthetic
provider/native credential fixture must be explicitly identified, use a temporary
database and unique test-owned vault entries, clean up those entries, and restore
the ordinary preview. It is not live GitHub authorization evidence. Production
code provides no fake-success mode. No CI or installer proof is claimed.

### Earlier native Windows fixture observations

The screenshots below were captured from the real Tauri/WebView2 window at
1280 by 800 content size. Its title explicitly identifies a **SYNTHETIC GitHub
Fixture**. A verification-only, external runner injected the deterministic test
provider into the real API, using a temporary SQLite database and an isolated
namespace in the actual Windows Credential Manager. No GitHub authorization,
installation, browser sign-in or real token was used.

The native sequence exercised unconfigured controls, a pending device code,
explicit organization selection, optional label retention, Save, refreshed
sidebar selection and persisted details. After restarting both API and desktop,
the account initially displayed Authorization not checked. An explicit check then
read the protected synthetic credential and verified it through the fixture
provider. Existing Project rows/schema and preexisting account metadata were
unchanged; one selected organization and one non-secret binding were added.
The uniquely referenced fixture credential and temporary database were removed
afterward. The ordinary three-Project preview was restored with its database
bytes unchanged.

| Observed state | Native capture |
| --- | --- |
| No App configured; Connect and Save unavailable | ![Unconfigured GitHub form](images/github-unconfigured.jpg) |
| Pending instructions, official verification URL, code and Cancel | ![Pending synthetic device authorization](images/github-device-pending.jpg) |
| Authorizing user separate from explicitly selected organization; existing owner identified | ![Explicit eligible owner selection](images/github-owner-selection.jpg) |
| Save persisted the selected owner and refreshed/selected its sidebar entry | ![Registered synthetic organization](images/github-registered-fixture.jpg) |
| Explicit successful check after API and desktop restart | ![Post-restart synthetic authorization check](images/github-restarted-check.jpg) |

These observations verify the local native, persistence and protected-store path
with a synthetic provider. They do not establish hosted GitHub compatibility or
successful live authorization. The separately Owner-confirmed live result above
is distinct from this earlier fixture evidence and does not authorize new exercises.

The [Add Project frontend](add-project.md) reuses protected repository discovery
and verified local registration. Issues/PRs,
repository mutation, agents/roles/messaging, another provider, general user login,
App private-key/installation-token management, automatic installation, account
editing/deletion, background synchronization and desktop packaging remain deferred.

## Provider and platform references

- [GitHub App device flow and token issuance](https://docs.github.com/en/apps/creating-github-apps/authenticating-with-a-github-app/generating-a-user-access-token-for-a-github-app).
- [Device-originated token refresh](https://docs.github.com/en/apps/creating-github-apps/authenticating-with-a-github-app/refreshing-user-access-tokens).
- [Public App metadata](https://docs.github.com/en/rest/apps/apps#get-an-app) and [accessible installations](https://docs.github.com/en/rest/apps/installations#list-app-installations-accessible-to-the-user-access-token).
- [Fetch Origin-header behavior](https://fetch.spec.whatwg.org/#origin-header).
- [Windows credential structure](https://learn.microsoft.com/en-us/windows/win32/api/wincred/ns-wincred-credentialw), [write](https://learn.microsoft.com/en-us/windows/win32/api/wincred/nf-wincred-credwritew) and [read](https://learn.microsoft.com/en-us/windows/win32/api/wincred/nf-wincred-credreadw).
