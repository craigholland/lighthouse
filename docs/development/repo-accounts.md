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

RepoAccountDB implements the Protocol through the existing SQLiteAdapter. It
owns parameterized SQL, canonical UUID text and domain mapping. It adds only:

```sql
CREATE TABLE IF NOT EXISTS repo_accounts (
    uid TEXT PRIMARY KEY NOT NULL,
    github_id INTEGER NOT NULL UNIQUE,
    login TEXT NOT NULL,
    account_type TEXT NOT NULL
        CHECK (account_type IN ('user', 'organization')),
    label TEXT NOT NULL DEFAULT ''
);
```

Duplicate GitHub IDs (including a changed login for the same ID) and local UUIDs
raise SQLite integrity errors without replacement. Editing/deleting is not
implemented. SQLite retains integer IDs exactly in its signed 64-bit range;
larger Python integers fail storage rather than being rounded. Storage failures
propagate. Lists return tuples and missing records return None. The shared
adapter now enables/verifies foreign keys before its normal transaction begins;
its lifecycle and strict read-only behavior are preserved. [Projects](projects.md)
reference the existing owner UUID, with many Projects permitted per owner.

## Explicit schema provisioning

Viewing Settings never initializes schema. Account reads return a sanitized 503
until an operator deliberately provisions repo_accounts. A valid empty table
returns an empty list. Preliminary Project schemas also require the separate
[backup/replacement procedure](database-upgrade.md#operator-procedure) before current
Project reads can succeed; account provisioning alone does not convert them.

Stop the local API before provisioning; select the intended existing database
and retain any operator backup outside the repository. From the root, using the
isolated Python 3.15+ environment described in the [verification contract](__ai__.md#verification-contract):

```powershell
$env:LIGHTHOUSE_DATABASE = "<absolute-path-to-existing-SQLite-file>"
@'
import os
from contextlib import closing
from pathlib import Path
from src.backend.infrastructure.adapters.sqlite.sqlite_adapter import SQLiteAdapter
from src.backend.infrastructure.database.repo_account_db import RepoAccountDB

database = Path(os.environ["LIGHTHOUSE_DATABASE"]).resolve(strict=True)
if not database.is_file():
    raise ValueError("Select an existing SQLite database file")
with closing(SQLiteAdapter(database)) as adapter:
    RepoAccountDB(adapter, initialize_schema=True)
print("Repo Account schema initialized; no account records inserted.")
'@ | .\.venv\Scripts\python.exe -
$provisionExitCode = $LASTEXITCODE
Remove-Item Env:LIGHTHOUSE_DATABASE
if ($provisionExitCode -ne 0) { throw "Repo Account schema initialization failed" }
```

Check that the Python command succeeds before restarting the separately launched
API. Initialization runs `CREATE TABLE IF NOT EXISTS` inside a transaction. It
is repeatable, preserves existing records and the `projects` table, and never
changes journal mode, rebuilds Projects or seeds accounts. This is not a migration
framework and does not repair an incompatible existing table. Imports and app
construction perform no provisioning.

## Read-only HTTP and UI

The metadata query operations are:

- GET `/api/repo-accounts`: persisted records, or `[]` for a valid empty table.
- GET `/api/repo-accounts/{repo_account_uid}`: one record by local UUID, or 404.

JSON uses RepoAccountModel, including a numeric `github_id`. Malformed UUIDs
return 422. Missing files/tables, invalid schema/records and unavailable storage
return sanitized 503 errors without internal paths or traces. Mutation methods
remain unavailable (405) on these paths. Verified selection uses a separate
protected registration endpoint, not a POST of arbitrary identity fields. Each
query opens, uses and closes its own existing
read-only database on the same worker thread with schema initialization disabled.
Project GET paths/methods and strict WAL behavior remain unchanged; their output
has the approved additive association fields described in [Projects](projects.md); see the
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
New unittest coverage uses test-owned in-memory storage and real temporary SQLite
files: strict metadata/domain translation, identities/duplicates, explicit
repeatable provisioning, existing Projects, reopen, read-only writes and errors.
HTTP tests cover both new routes, unavailable and invalid states, same-thread
concurrent request ownership, and byte/sidecar preservation including committed
WAL data. Frontend tests cover list/detail states, exact large IDs, label fallback,
navigation, cancellation/retry and disabled form actions. Existing Project tests
remain part of the complete suites.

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
