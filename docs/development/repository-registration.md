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
These gates cannot interrupt blocking I/O or make GitHub, vault and SQLite atomic.
Installation discovery's older between-page timing limit remains; the enclosing
repository workflow rejects its late success. See the
[authorization guide](github-authorization.md) for cross-store recovery limits.

## Delivery boundary

This stage supplies backend application discovery. Protected HTTP discovery and
fresh Project registration are the next stage of the same Pass 2 assignment.
The Add Project form, selection controls, Save/Cancel workflow and live acceptance
remain Pass 3. Do not infer durable authorization from a selection, use live
credentials in tests, upgrade the live database or perform live registration.

Run the [verification contract](__ai__.md#verification-contract). Deterministic
provider/store fixtures exercise successful empty results, public/private/archive
policy, names and stable identities, pagination/caps, malformed or scoped evidence,
refresh, generation changes, failures and late final results. They are synthetic
evidence, not live GitHub integration proof.
