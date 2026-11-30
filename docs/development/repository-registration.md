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

The existing global SQLite repository uniqueness constraint is authoritative for
concurrent duplicate prevention. `ProjectDB.add()` issues INSERT before schema
reads, serializing competing writers without a deferred read-to-write upgrade.
It checks supported DDL/absence of Project triggers within the same transaction
before commit, including integrity-error translation. Unsupported schemas/triggers
roll back all transactional writes. No blind BUSY retries or generic transaction
framework is added. A duplicate reports `duplicate_repository`, never replaces
the winner. A write followed by a lost acknowledgement reports unconfirmed
creation; no inferred success, automatic retry or idempotency guarantee is claimed.
Check Projects after storage recovers before deliberately retrying.

## Protected HTTP contract

| Method/path | Request | Success |
| --- | --- | --- |
| POST `/api/repo-accounts/{repo_account_uid}/repositories` | `{}` | 200, `{"repositories": [...]}` |
| POST `/api/projects` | account UUID, repository decimal string, required name/description | 201, persisted six-field ProjectModel |

Discovery is POST because it may rotate protected credentials. Both routes reuse
the existing method-aware `GithubRequestBoundary`, trusted host allowlist, exact
Origin, process-session CSRF header, JSON media type, streamed 4096-byte body
bound and sanitized validation. Responses, including handled failures, are
`Cache-Control: no-store` with the existing security headers. Bootstrap CSRF comes
from GET `/api/github/configuration`; no second security mechanism is introduced.
Browser protections are not autonomous-agent authentication.

```json
{"repo_account_uid":"00000000-0000-4000-8000-000000000001","github_repository_id":"9223372036854775807","name":"My Project","description":""}
```

New repository/owner IDs in selection JSON and repository IDs in **all** Project
JSON are canonical decimal strings in the inclusive range 1–9223372036854775807.
Registration rejects JSON numbers, floats, booleans, signs, spaces, leading zeros,
exponents and overflow. Native Python/domain models and SQLite retain integers.
Internal uids/FKs are UUID strings in JSON and native UUIDs in Python. The existing
Repo Account `github_id` numeric wire contract retains its exact-token frontend
parser; it is not silently converted through an unsafe JavaScript number.

| HTTP/code | Meaning |
| --- | --- |
| 403 | Untrusted/missing Origin or missing/invalid process CSRF; no operation runs. |
| 400 / 413 / 415 / 422 | Untrusted host / oversized body / non-JSON / invalid input. Protected validation never echoes input. |
| 404 `account_not_found` / `repository_inaccessible` | Missing local account / repository absent from current authorized scope. |
| 409 `authorization_missing` / `reconnect` / `authorization_unusable` / `unconfigured` | Connect, reconnect or correct App setup before proceeding. |
| 409 `repository_archived` / `duplicate_repository` | Repository is archived / already registered globally. |
| 503 `provider_rate_limited` | Wait for the bounded `Retry-After` hint before retrying. |
| 503 `provider_unavailable` / `provider_invalid_response` | No successful observation; outage, elapsed budget or invalid/incomplete evidence. |
| 503 `credential_store` / `credential_storage_unavailable` | Protected storage is unavailable/failed; no plaintext fallback. |
| 503 `storage_unavailable` | Database/output acknowledgement could not be confirmed; creation may have committed. |

Existing Project/account metadata GETs remain unprotected read-only operations,
with their existing absence/storage semantics. No arbitrary Project mutation,
metadata update or delete HTTP endpoint is added. Outer composition injects the
device, account-Save, current-verifier and discovery graph explicitly together;
the fresh Project-registration service is assembled from those inward owners.

## Delivery boundary

The [Add Project frontend](add-project.md) consumes these contracts with account/
repository selection, editable metadata and guarded Save/Cancel/recovery. A selection
is not durable authorization. Automated/native synthetic tests use isolated stores
and databases. Live database upgrade, authorization checks and acceptance require
explicit Owner authority; each live Save requires Owner selection and approval.

Run the [verification contract](__ai__.md#verification-contract). Deterministic
provider/store fixtures exercise successful empty results, public/private/archive
policy, names and stable identities, pagination/caps, malformed or scoped evidence,
refresh, generation changes, failures and late final results. Actual temporary
SQLite/API tests verify fresh registration, exact wire IDs, protected endpoints,
simultaneous duplicate requests, schema-trigger rollback and lost acknowledgements.
Frontend fixtures retain IDs above 2**53 through the signed-64-bit maximum without
rounding. They are synthetic evidence, not live GitHub integration proof.
