# Projects: repository identity and persistence

The Project foundation uses standardized uid records, internal CRUD and SQLite constraints.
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
`ValueError`. Other SQLite/operational failures propagate, rather than being
misclassified as duplicate registration or absence. Targeted dictionary tests
enforce these same relevant guarantees.

ProjectDB uses parameterized SQL, canonical UUID text and exact integers. SQLite
owns numeric uniqueness; `ON CONFLICT(github_repository_id) DO NOTHING` distinguishes
that conflict without relabeling other integrity failures. Conditional metadata
updates match every association field atomically; failed matches distinguish
absence from reassignment. Each call owns one adapter transaction. Separate service
read/save calls do not gain a shared transaction. Creation obtains the SQLite
writer with INSERT before reading schema, avoiding a deferred lock upgrade for
competing registrations. The supported-schema/trigger guard still runs before
commit and integrity-error translation; unsupported transactional writes roll back.

## Current schema and foreign keys

```sql
CREATE TABLE projects (
    uid TEXT PRIMARY KEY NOT NULL,
    repo_account_uid TEXT NOT NULL REFERENCES repo_accounts(uid),
    github_repository_id INTEGER NOT NULL UNIQUE
        CHECK (typeof(github_repository_id) = 'integer' AND github_repository_id > 0),
    github_repository TEXT NOT NULL,
    name TEXT NOT NULL,
    description TEXT NOT NULL
);
```

The additional CHECK enforces positive integer storage even for direct SQL, since
SQLite INTEGER affinity alone permits fractional/other values. SQLite's integer
storage is signed 64-bit; models and ProjectDB also reject out-of-range/non-integer
native inputs before binding. Uniqueness uses numeric identity, never mutable names.

SQLiteAdapter enables and verifies `PRAGMA foreign_keys=ON` while initially in
autocommit mode, then enters its existing `autocommit=False` transaction model.
SQLite would ignore that setting inside an already-open transaction. This applies
to memory, file, existing-only and read-only connections; the latter retain their
EXCLUSIVE locking safeguard before any database read. Journal mode, transaction
ownership, same-thread lifetime and strict WAL-read limitations are unchanged.
Foreign keys also protect existing authorization relationships. No credential
operations occur in ProjectDB. Account/binding schemas follow the uid standard
through the deliberate consolidated upgrade below.

ProjectDB can deliberately initialize a missing current Project table only after
`repo_accounts` exists. It never replaces an existing table. Ordinary operations
require recognized current DDL, including constraints; missing/obsolete/unknown
schemas fail explicitly. Recognition normalizes layout/casing outside SQL literals,
preserving token boundaries and non-ASCII identifier characters, not arbitrary SQL
equivalence. A differently authored but similar schema requires
operator investigation, not automatic repair. Ordinary access rejects Project
triggers, which could otherwise suppress inserts or change failure semantics.

## Explicit database upgrade

The consolidated [operator procedure](database-upgrade.md#operator-procedure) replaces
Project-only replacement. It supports the complete pre-Add Project, Pass 1 and final
uid schema graphs, preserves all non-preliminary Projects and existing owner UUIDs,
and assigns independent binding UUIDs once. It preserves credential namespace,
references, metadata and refresh state without protected-store operations. Current
schema execution retains all records/identities without DDL or UUID generation.
Unknown, mixed or partial schemas stop rather than guessing. Application startup,
reads, construction and CRUD never migrate data. Live upgrade remains a separate
Owner operation after reviewed code is merged; implementation verification uses
isolated temporary databases only.

## Read-only API compatibility and verification

GET `/api/projects` and `/api/projects/{UUID}` retain paths/methods, 404 absence,
422 invalid UUID, sanitized 503 storage failure, no-store responses and same-worker
read-only ownership. Output includes owner UUID and repository ID with the existing
fields. All Project JSON serializes the external repository ID as a canonical
decimal string, including 9007199254740993 and the signed-64-bit maximum; Python
and SQLite retain integers. The existing frontend validates/retains all six fields
without rounding while preserving its visible exploration behavior. The protected
creation/discovery routes and status codes are documented
[separately](repository-registration.md#protected-http-contract).

Run the full [verification contract](__ai__.md#verification-contract). Focused tests
use actual SQLite plus test-owned mocks for validation, immutable associations,
duplicates, strict IDs, FK enforcement, reopen/read-only/WAL behavior and rollback.
`tests/test_database_upgrade.py` runs the consolidated upgrade module/flags on
temporary files, verifies all supported source graphs, binding/owner/Project identity
preservation, backup/rollback, unknown/dependent-schema rejection, safe repetition
and no implicit upgrade through ordinary construction/API reads. No live database replacement,
GitHub repository requests or protected credential operations belong to these checks.
