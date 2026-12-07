# Authorized repository discovery and Project registration

## Current backend discovery

`RepositoryDiscoveryService` accepts a registered Repo Account's local UUID.
`AccountAuthorizationService` verifies its current App/client, authorizing user,
installation, owner and protected credential generation. It reuses the existing
durable refresh claim, protected write/readback and uncertain-rotation policy.
Device attempts, account Save and retained-access verification have separate
owners with directly injected provider/store capabilities. Outer API composition
selects those capabilities; services do not extract them from other services.

The infrastructure adapter uses GitHub's
[installation-scoped user-token repository endpoint](https://docs.github.com/en/rest/apps/installations#list-repositories-accessible-to-the-user-access-token),
GET `/user/installations/{installation_id}/repositories`. It accepts the existing
GitHub App user access token and requires repository **Metadata: read**. No App
private key, installation token, permission expansion or public search is used.
Only repositories accessible to both the installation and authorizing user are
eligible. No GitHub writes occur.

Each response validates exact positive signed-64-bit repository/owner IDs, owner
scope, names, booleans and description. Missing/null descriptions become empty
strings at this translation boundary. Pagination validates the fixed HTTPS
endpoint, links, counts, duplicate IDs and complete final results. Limits are 100
rows/page, 100 pages and 1 MiB/response; an exceeded cap is a visible failure,
never silently truncated success. Rate-limit backoff reuses the existing provider
policy. Successful complete empty access is distinct from provider/storage errors.

The native frozen/slotted `GithubRepository` is an observation without a local
uid. Archived observations never enter selections. Selections include public and
private repositories, sort by casefolded name, exact name and numeric ID, and
include `already_registered` plus optional `project_uid`. Registration status uses
stable numeric identity across all Projects, including renamed repositories.
`RepositorySelection` keeps native integer IDs but serializes new external IDs
as canonical decimal strings, including values above JavaScript's safe range.

Authorization is rechecked after provider work and Project classification,
including the exact protected token pair, binding uid/reference/state/metadata,
owner identity and expiry. Repository observation and classification reject
results beyond their nominal 45-second budgets, including the final response.
These gates cannot interrupt blocking I/O or make GitHub, vault and PostgreSQL atomic.
Installation discovery's older between-page timing limit remains; the enclosing
repository workflow rejects its late success. See the
[authorization guide](github-authorization.md) for cross-store recovery limits.

## Fresh backend registration

`ProjectRegistration` accepts only `repo_account_uid`, a native integer
`github_repository_id`, `name` and `description`. It shares `ProjectUpdate`'s
descriptive validation: trim a nonblank name and preserve required description
text verbatim, including empty text. It accepts no GitHub full name or credentials.
`ProjectRegistrationService` reauthorizes and retrieves complete current repository
metadata on every Save. A missing, archived or foreign-owner repository fails;
the verified current full name supports renames without changing numeric identity.
The service rechecks the retained generation immediately before passing one
`ProjectCreate` to the existing canonical `ProjectService.create()` path. That
owner generates the Project UUID and persists the native domain object.

The global PostgreSQL repository uniqueness constraint arbitrates concurrent
duplicate registration. After provider/protected checks finish outside a database
transaction, the final scope locks and revalidates current binding/account
metadata and joins canonical ProjectService.create. Repositories do not commit
independently. A failure rolls back all database effects. Alembic owns schema;
startup does not recognize/repair arbitrary legacy DDL. No blind database retry
or generic transaction framework is added. A duplicate reports duplicate_repository
without replacing the winner. A lost commit acknowledgement remains unconfirmed;
check Projects after storage recovers before deliberately retrying.



## Native desktop contract

DiscoverRepositories takes the Repo Account UUID. RegisterProject takes the
Repo Account UUID, exact repository ID, name and description. Discovery remains a
protected operation because it may rotate credentials. Rust maps native signed
64-bit provider IDs to canonical decimal strings in React, never JavaScript
numbers. Project state is included in discovery and metadata. Inactive Projects
retain their association and UID; they are not eligible for a duplicate Save.

The native Owner listener authenticates requests, bounds them to 4 KiB, and
returns curated errors. Distinguish missing account/repository (NOT_FOUND),
duplicate repository (ALREADY_EXISTS), invalid input (INVALID_ARGUMENT),
unusable authorization (FAILED_PRECONDITION), and provider/storage failure
(UNAVAILABLE). The fixed outcome-unknown flag and optional retry-after hint
survive the Rust bridge. An unknown Save triggers readback across ALL Project
states and never automatically resubmits. See [specification 7.13](agent_registry/agent-registry-nodes-communication-spec-v3.md#713-mvp-11a-desktop-migration-handoff).

HTTP exposes health only. Native metadata operations do not contact the provider
or claim live authorization. Worker-local SQL and the existing Services retain
transaction ownership.

## Delivery boundary

The [Add Project frontend](add-project.md) consumes these contracts with account/
repository selection, editable metadata and guarded Save/Cancel/recovery. A selection
is not durable authorization. Automated/native synthetic tests use isolated stores
and databases. Live schema evolution, authorization checks and acceptance require
explicit Owner authority; each live Save requires Owner selection and approval.

Run the [verification contract](__ai__.md#verification-contract). Deterministic
provider/store fixtures exercise successful empty results, public/private/archive
policy, names and stable identities, pagination/caps, malformed or scoped evidence,
refresh, generation changes, failures and late final results. Actual temporary
PostgreSQL and TLS native tests verify exact IDs, protected entry points, durable
registration and lost acknowledgements. Repository tests verify competing writes.
Frontend fixtures retain IDs above 2**53 through the signed-64-bit maximum without
rounding. They are synthetic evidence, not live GitHub integration proof.
