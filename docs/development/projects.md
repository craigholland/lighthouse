# Projects: repository identity and persistence

The Project foundation uses standardized uid records, internal CRUD and PostgreSQL constraints.
The [Add Project frontend](add-project.md) consumes authorized repository discovery,
fresh eligibility checks and protected registration endpoints from the
[backend](repository-registration.md). Controlled live acceptance requires Owner
selection and approval for each repository Save.

## Identity and field ownership

The frozen, slotted native `Project` has six required fields:

| Field | Meaning |
| --- | --- |
| `uid: UUID` | Permanent local Lighthouse identity. |
| `repo_account_uid: UUID` | Permanent local identity of the registered repository owner. One owner can have many Projects. |
| `github_repository_id: int` | Permanent GitHub identity, unique across all Projects, including different owners/names. |
| `github_repository: str` | Last known GitHub-owned `owner/repository` full name. Ordinary updates cannot alter it. |
| `name: str` | Lighthouse-owned, editable display name. |
| `description: str` | Lighthouse-owned, editable description; empty text is allowed. |

The native dataclass does not validate or contact GitHub. Frozen, extra-forbidding
Pydantic `ProjectCreate` requires all five non-local-ID fields. UUIDs are validated;
numeric repository IDs must be strict integers from 1 through 9223372036854775807,
rejecting Booleans, floats and string coercion. Name/full name are trimmed and
nonblank; the repository needs exactly two nonempty whitespace-free components.
Description is a required strict string, preserved verbatim. `ProjectModel` adds
the required local UUID and supports attribute validation from the native object.

`ProjectUpdate` contains only required `name` and `description`, sharing their
validation with creation. Updates replace both fields completely. Extra fields,
nulls, partial updates and association changes are rejected; no sentinel behavior
or provider-driven rename operation exists in this increment.

## Service and storage contract

`ProjectService.create(ProjectCreate)` generates one UUID, constructs one native
Project, calls `ProjectRepository.add()` and returns `ProjectModel`. Its complete
keyword convenience form constructs `ProjectCreate` and delegates to that same
canonical path. These internal inputs do not themselves prove GitHub eligibility.
The protected registration workflow reauthorizes and fetches current owner-scoped
repository evidence before calling this path. Discovery returns public/private
unarchived repositories and annotates existing Projects by numeric identity.

`get()` returns output or None; `list()` returns an output tuple without a sorting
policy. `update(UUID, ProjectUpdate)` uses immutable replacement and preserves all
four identity/association fields. Internal `delete()` remains available; no new
general update/delete route or UI control is exposed. Verified creation alone has
the separately protected POST route.

The existing five-operation, application-owned Protocol stores native values:

- `add`: new local UUID, globally unique numeric repository ID, existing Repo Account.
- `get`/`list`: absence/empty results are distinct from operational failures.
- `save`: update only existing descriptive data; never insert or change association.
- `delete`: True if removed, False if absent; other failures propagate.

`DuplicateRepositoryError.github_repository_id` identifies a registered repository;
`ProjectRepoAccountNotFoundError.repo_account_uid` identifies a missing owner;
`ProjectAssociationError.project_uid` identifies a rejected reassignment. All are
domain-owned. Missing update/save/delete uses `ProjectNotFoundError` with the UUID
as its argument. Duplicate local UUIDs and invalid native numeric IDs raise
`ValueError`. Other constraints and operational failures become sanitized
`PersistenceError`, distinct from conflicts/absence. Targeted dictionary tests
cover application guarantees; actual PostgreSQL tests prove storage behavior.

The infrastructure ProjectRepository uses native UUID/BIGINT ORM mappings and
named-constraint translation. Services receive both repository and transaction
capability. Create/update/delete scopes are short writes; get/list scopes are
PostgreSQL READ ONLY. Update joins its read/save calls atomically; the repository
locks and rereads the row before replacing descriptive fields. Concurrent complete
replacements serialize with last-writer wins. Global repository uniqueness and
owner FK are database-enforced; no repository commits the shared transaction.

## Current schema and foreign keys

Alembic revision `20261130_01` creates public.projects with a native UUID primary
key, indexed UUID owner FK, unique positive BIGINT repository ID and required
repository/name/description TEXT. All fields are non-null; UUID generation is
application-owned. [Full schema and lifecycle](postgresql.md#schema-and-mapping)
also covers RepoAccount and AuthorizationBinding. Domain fields remain unchanged.

## Explicit database upgrade

Follow [PostgreSQL provisioning](postgresql.md#provisioning), not the retained
retired legacy upgrade module. Alembic alone owns reviewed evolution. No startup
DDL, SQLite fallback or SQLite data migration is provided. Do not repurpose the
Owner's existing data/credentials for automated verification.

## Read-only API compatibility and verification

GET `/api/projects` and `/api/projects/{UUID}` retain paths/methods, 404 absence,
422 invalid UUID, sanitized 503 storage failure, no-store responses and same-worker
read-only ownership. Output includes owner UUID and repository ID with the existing
fields. All Project JSON serializes the external repository ID as a canonical
decimal string, including 9007199254740993 and the signed-64-bit maximum; Python
and PostgreSQL retain integers. The existing frontend validates/retains all six fields
without rounding while preserving its visible exploration behavior. The protected
creation/discovery routes and status codes are documented
[separately](repository-registration.md#protected-http-contract).

Run the full [verification contract](__ai__.md#verification-contract). Focused
actual PostgreSQL tests cover UUID/BIGINT, strict identities, immutable association,
duplicates/FKs, read-only enforcement, commit/rollback, cleanup and concurrency.
Alembic tests cover fresh provision, repeat upgrade, downgrade and transactional
migration failure. Legacy direct tests are retired; real PG coverage remains. No live database replacement,


GitHub repository requests or protected credential operations belong to these checks.
