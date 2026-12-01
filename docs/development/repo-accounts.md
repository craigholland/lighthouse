# Repo Accounts

A Repo Account stores metadata about a GitHub repository-owning individual or
organization. The owner may differ from the person authorizing access. The local
UUID identifies the Lighthouse record; GitHub's positive numeric account ID is
the unique external identity. A mutable login or optional display label is not
that identity. Stored metadata does **not** establish active GitHub authorization.

## Responsibilities and schema

The frozen, slotted `RepoAccount` domain dataclass contains only `uid`, `github_id`,
`login`, `account_type` (`user` or `organization`) and `label` (default empty).
Pydantic `RepoAccountCreate` validates supplied metadata: strict positive integer
ID, required nonblank login, canonical account type, optional string label, no
nulls or extra fields. Login and label are trimmed. `RepoAccountModel` adds the
required local UUID and supports domain attribute validation.

RepoAccountService constructor-injects the three-operation RepoAccountRepository
Protocol: `add`, `get`, `list`, all in domain types. Its internal `create()` generates
a UUID, stores a domain object and returns a model. `get()` returns a model or
None; `list()` returns a tuple. The [GitHub registration workflow](github-authorization.md)
now supplies verified installation-owner metadata to this unchanged service.
There is no manual identity-registration command or unrestricted HTTP write.

The PostgreSQL RepoAccountRepository implements the same native three-operation
Protocol. RepoAccountService receives the repository and explicit transaction
capability; create owns a write scope, get/list readonly scopes. Repositories
flush/map without independently committing. Duplicate local/GitHub identities
raise ValueError without replacing owner metadata; other operational failures
use sanitized PersistenceError. Missing records return None and lists are tuples.

Native UUID and exact signed-64-bit BIGINT persist identities. Checked account
type and positive external ID, unique GitHub identity and Project/binding foreign
keys are database-enforced. [Full schema](postgresql.md#schema-and-mapping).

## Explicit schema provisioning

Viewing Settings never initializes schema. Apply reviewed
[Alembic migrations](postgresql.md#provisioning) to the explicitly configured
PostgreSQL 17 database. Startup/queries never provision or repair tables. Missing
or mismatched schema is a sanitized storage failure; a valid empty table returns
an empty list. No table-by-table SQLite setup or legacy data conversion is active.

## Read-only HTTP and UI

The metadata query operations are:

- GET `/api/repo-accounts`: persisted records, or `[]` for a valid empty table.
- GET `/api/repo-accounts/{repo_account_uid}`: one record by local UUID, or 404.

JSON uses RepoAccountModel, including numeric github_id. Malformed UUIDs return
422. Unavailable storage, missing tables, invalid records or schema revision
mismatch produce sanitized 503 errors. Mutation methods remain unavailable (405)
on these metadata paths. Verified selection uses a separate protected registration
endpoint. Each synchronous request owns its Session on one worker; the service
ends its READ ONLY scope and releases the connection before returning. Project
GET wire/status contracts are unchanged; see the
[workspace workflow](workspace-ui.md#boundaries-and-lifecycle).



Settings → Repo Account loads the account list on its first expansion. It caches
that list for the App lifetime; folding navigation does not refetch it or Projects.
Successful registration explicitly refreshes it and selects the returned account.
Failures remain visible with explicit Retry; they never become an empty account
list. Account rows scroll independently, use a supplied label or fall back to
login, and retain Add Repo Account below the list. Selecting a record fetches its
current detail. Superseded responses are ignored; the old detail is never shown
under a new selection.

Details show any label, login, Individual/Organization type, exact numeric GitHub
ID and Lighthouse UUID, with a notice that stored metadata does not establish
authorization. The typed client preserves each JSON integer token as decimal
display text to avoid JavaScript number rounding. Older engines without JSON
source context may display safe integers; unsafe IDs fail visibly instead of
silently changing identity. No new parsing dependency is introduced.

The Add form retains fixed GitHub, an optional editable local label and Cancel
with draft discard/focus return. Connect stays disabled until setup is ready;
Save requires unexpired authorization and one explicitly selected verified owner.
The [authorization guide](github-authorization.md) covers credentials, bindings,
local write protection and recovery. Stored details default to not-checked and
offer a current authorization check; metadata alone is never a healthy status.

## Verification and limits

Use the [existing verification commands](__ai__.md#verification-contract).
Current tests use test-owned repositories plus actual PostgreSQL/API integration
for identity, uniqueness, read-only behavior, failed storage, Session lifetime and
concurrency. Frontend tests retain exact large IDs, label fallback, navigation,
cancellation/retry and form guards. Legacy direct tests are retired; real PG coverage remains.



The earlier Part 2 native captures below use explicitly labeled synthetic accounts persisted in a
temporary database, never seeded into an ordinary development database:

- [Stored list and individual details](images/repo-account-user.jpg).
- [Organization with login fallback and exact large ID](images/repo-account-organization.jpg).
- [Long account list with Add still available](images/repo-account-long-list.jpg).
- [Disabled form with stored accounts present](images/repo-account-form.jpg).

Actual versions, checked commit, counts and review findings belong in the PR.
GitHub device flow/registration is implemented separately; the Owner has confirmed
the live Repo Account workflow. Project owner relationships are now persisted.
The [backend discovery/Project registration](repository-registration.md) is
consumed by the [Add Project form](add-project.md); account update/delete, new frameworks,
packaging and process orchestration remain deferred.
