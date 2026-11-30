# Projects: repository identity and persistence

Add Project Pass 1 implements the domain, internal CRUD and SQLite foundation.
**Add Project is still a frontend placeholder.** Authorized repository discovery,
live eligibility checks and registration endpoints belong to Pass 2; UI selection
and live Project acceptance belong to Pass 3. No repository HTTP calls are added.

## Identity and field ownership

The frozen, slotted native `Project` has six required fields:

| Field | Meaning |
| --- | --- |
| `id: UUID` | Permanent local Lighthouse identity. |
| `repo_account_id: UUID` | Permanent local identity of the registered repository owner. One owner can have many Projects. |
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
canonical path. Supplied associations are internal application inputs for now,
not proof of GitHub eligibility. Future selection must use a registered owner's
accessible public/private repositories, exclude archived repositories, and leave
already-registered entries visible but unavailable. None of that discovery runs yet.

`get()` returns output or None; `list()` returns an output tuple without a sorting
policy. `update(UUID, ProjectUpdate)` uses immutable replacement and preserves all
four identity/association fields. Internal `delete()` remains available; no new
Project write route or UI control is exposed.

The existing five-operation, application-owned Protocol stores native values:

- `add`: new local UUID, globally unique numeric repository ID, existing Repo Account.
- `get`/`list`: absence/empty results are distinct from operational failures.
- `save`: update only existing descriptive data; never insert or change association.
- `delete`: True if removed, False if absent; other failures propagate.

`DuplicateRepositoryError.github_repository_id` identifies a registered repository;
`ProjectRepoAccountNotFoundError.repo_account_id` identifies a missing owner;
`ProjectAssociationError.project_id` identifies a rejected reassignment. All are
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
read/save calls do not gain a shared transaction.

## Current schema and foreign keys

```sql
CREATE TABLE projects (
    id TEXT PRIMARY KEY NOT NULL,
    repo_account_id TEXT NOT NULL REFERENCES repo_accounts(id),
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
operations or schema changes to Repo Account/authorization owners are added.

ProjectDB can deliberately initialize a missing current Project table only after
`repo_accounts` exists. It never replaces an existing table. Ordinary operations
require recognized current DDL, including constraints; missing/obsolete/unknown
schemas fail explicitly. Recognition normalizes layout/casing outside SQL literals,
preserving token boundaries and non-ASCII identifier characters, not arbitrary SQL
equivalence. A differently authored but similar schema requires
operator investigation, not automatic repair. Ordinary access rejects Project
triggers, which could otherwise suppress inserts or change failure semantics.

## Explicit table replacement

**Use only after the reviewed code is merged and the Owner deliberately schedules
the operation. This pass does not authorize running it on the live database.**

1. Stop the backend, desktop and every other process using the selected database.
2. Resolve the exact existing database file. Choose a new backup filename in an
   existing local directory outside the source checkout/Git. Do not select a
   replacement database or change journal mode.
3. From the repository root, run the following command with those absolute paths:

   ```powershell
   .\.venv\Scripts\python.exe -m src.backend.infrastructure.database.replace_project_table `
       --database "<absolute-existing-database-path>" `
       --backup "<absolute-new-backup-path-outside-Git>" `
       --replace-obsolete-projects
   if ($LASTEXITCODE -ne 0) { throw "Project table replacement failed; inspect the retained backup and selected database." }
   ```

4. Read the receipt's paths, `previous_project_count` and `result`. Keep the backup.
   `replaced` means only recognized obsolete Projects were discarded;
   `already-current` means the current table and every registered Project were kept.
5. Restart the separately launched backend/desktop against the same database after
   successful verification. A replaced table is empty; Add Project remains a
   placeholder until later passes. Existing Repo Account metadata remains available.

The command resolves an existing file with `mode=rw`, reserves the backup file
exclusively and creates a consistent SQLite backup before inspecting the table
layout/count and relationship schemas. A read snapshot ties backup to inspection.
It verifies the existing Repo Account and authorization DDL against their current
owners, snapshots their rows and all non-Project schema, and checks integrity/FKs.
It refuses missing/unknown schemas, custom preliminary indexes/triggers and incoming
Project foreign keys (including case variants), so DROP cannot discard dependent
data. It never provisions prerequisite tables or accesses Windows credentials.

Only the known four-field preliminary table is dropped/recreated, in one adapter
transaction. The command verifies the complete current DDL/constraints, an empty
replacement table, unchanged account/binding rows and other schema, unchanged
journal mode, integrity and foreign-key consistency before committing. A failure
rolls back DDL; its backup, including an incomplete backup if copying failed, is
retained for investigation. No success receipt is emitted for an uncertain/failed
operation. Already-current execution performs no DDL and preserves Projects; use a
fresh backup path each time. Imports, startup, reads, construction and CRUD never
invoke the replacement command.

## Read-only API compatibility and verification

GET `/api/projects` and `/api/projects/{UUID}` retain paths/methods, 404 absence,
422 invalid UUID, sanitized 503 storage failure, no-store responses and same-worker
read-only ownership. Output adds owner UUID and numeric repository ID to the existing
fields. JSON retains the exact integer token, including 9007199254740993 and the
signed-64-bit maximum. The unchanged frontend reads only its existing string fields
and does not use the new numeric ID. Precision-safe frontend consumption is Pass 3.

Run the full [verification contract](__ai__.md#verification-contract). Focused tests
use actual SQLite plus test-owned mocks for validation, immutable associations,
duplicates, strict IDs, FK enforcement, reopen/read-only/WAL behavior and rollback.
`tests/test_project_table_replacement.py` runs the documented module/flags as a
separate process against temporary files, verifies backup/preservation, rollback,
unknown/dependent schemas, safe re-execution after registration and no implicit
replacement through normal construction/API reads. No live database replacement,
GitHub repository requests or protected credential operations belong to these checks.
