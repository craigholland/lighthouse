# Record identities and explicit database upgrade

The [Record Identity Standard](../architecture/standards/Craig-Architecture.md#record-identity-standard)
requires independent immutable UUID primary keys named `uid`; foreign keys use
`<entity>_uid`. Python stores native UUID objects and application creation uses
`uuid4()`. Lighthouse SQLite stores canonical UUID text as an explicitly non-null
primary key. Natural/provider identities have separate uniqueness constraints.

## Identity inventory

| Concept | Local identity / relationship | Other identity semantics |
| --- | --- | --- |
| Project | `uid`, `repo_account_uid` | Numeric `github_repository_id` is external and globally unique; full name is mutable GitHub metadata. |
| RepoAccount | `uid` | Numeric `github_id` remains the external owner identity. |
| AuthorizationBinding | Independent `uid`, unique `repo_account_uid` | GitHub user/App/installation IDs remain integers; public `client_id`, protected `credential_key`, timestamps and refresh state retain their meaning. |
| Agent | `uid`; no new persistence | Global identity, with no Project/role relationship. |
| ProjectRole | `uid`, `project_uid`; no new persistence | Role data/declared permissions only. |
| GithubApp / GithubUser / GithubOwner | No local record UUID | Provider `id`, `github_id`, `installation_id` retain numeric semantic identities. |
| Device attempt / candidate | No persistent record UUID | Opaque `attempt_id`, `candidate_id` and private attempt keys remain transient strings. |
| Token pair / credential reference | No new application entity | Protected values and opaque store keys; database namespace and key values do not change. |
| Frontend navigation | `uid` references local records | HTML DOM `id` attributes are unrelated and retain their existing values. |

Models, services, Protocols, exceptions, SQL, API path-parameter names and existing
frontend selection/React keys use the same local names. JSON `id` is intentionally
replaced by `uid`, with no aliases or duplicate fields. URL structure is unchanged.
Candidate output references an existing account with `repo_account_uid` while its
opaque candidate key remains `candidate_id`. Authorizing-user `id` remains external.

## Final tables

All three active tables have `uid TEXT PRIMARY KEY NOT NULL`:

- `repo_accounts`: unchanged positive numeric GitHub ID, login, account type and label;
  GitHub ID remains UNIQUE and the existing type constraint remains.
- `projects`: required `repo_account_uid REFERENCES repo_accounts(uid)`, globally
  UNIQUE numeric repository ID, positive-integer CHECK, full name, name, description.
- `repo_account_authorizations`: required UNIQUE `repo_account_uid REFERENCES
  repo_accounts(uid)`, the existing authorizing-user/App/installation/client metadata,
  UNIQUE credential reference, evidence timestamp and checked refresh-state values.

Binding creation generates an independent UUID in application behavior. Reconnect
reuses the previous binding UUID even when tokens/references are replaced. Persistence
upsert only updates a binding with that same UUID; a competing different identity is
rejected, never silently installed. Refresh claim/completion compare the account
relationship, credential reference and state without changing UUID. Migration copies
refresh state explicitly rather than calling ordinary save(), which resets it to ready.

## Supported starting graphs

| State | Existing schemas | Upgrade result |
| --- | --- | --- |
| Pre-Add Project | Four-field preliminary Projects with `id`; Repo Accounts with `id`; binding `account_id` primary key. | Preserve owner UUIDs/values and every binding metadata/reference/state; assign binding UUIDs once; discard only preliminary Projects. |
| Add Project Pass 1 | Six-field Projects with `id`/`repo_account_id`, numeric repository uniqueness/CHECK; the same old owner/binding schemas. | Preserve every Project UUID/field/association and owner UUID/value; assign binding UUIDs once, retaining all metadata/references/state. |
| Current | Complete three-table `uid` graph above. | Verify and back up only; no DDL, record writes or UUID generation. Newly registered Projects remain. |

Recognition compares complete known DDL conservatively, preserving token boundaries,
quoted literals and non-ASCII identifier content. Unknown, mixed, partial or incompatible
graphs stop. Additional tables, views, triggers or explicit indexes are unsupported and
require investigation; nothing is guessed or discarded. All expected record UUIDs,
metadata, integers and relationships are validated before rebuild. A malformed legitimate
Project stops the upgrade rather than being treated as disposable preliminary data.

## Operator procedure

**Implementation/tests use isolated databases only. Upgrade the live database only
as a separately deliberate operation after the revised code is reviewed and merged.**

1. Stop the backend, desktop and every other process using the selected database.
2. Resolve its exact existing file path; retain that location so the Windows credential
   namespace remains unchanged. Choose a new backup filename in an existing local
   directory outside Git/source checkouts. Do not copy the application to a new DB.
3. From the repository root in the existing Python 3.15+ environment, run:

   ```powershell
   .\.venv\Scripts\python.exe -m src.backend.infrastructure.database.upgrade_database `
       --database "<absolute-existing-database-path>" `
       --backup "<absolute-new-backup-path-outside-Git>" `
       --upgrade-record-identities
   if ($LASTEXITCODE -ne 0) { throw "Database upgrade failed; inspect the selected database and retained backup." }
   ```

4. Check the receipt's exact paths, starting state, final schemas, record counts and
   discarded preliminary count. Keep the backup. `already-current` preserves all
   record UUIDs/values and requires a new backup path for another run.
5. Restart the separately launched backend/desktop against that same file only after
   successful verification. No new GitHub grant is required merely because names changed.

The command opens an existing file, anchors a source read snapshot, reserves the
backup exclusively and creates/checks a consistent SQLite backup first. It then
validates the complete relevant schema, records, integrity and foreign keys. One
controlled transaction drops old child tables before their parent, recreates the
canonical parent/children and copies validated records. **Foreign keys stay ON.**
Existing owner/Project UUID strings, credential references, authorization metadata
and ready/refreshing/attention states are copied exactly. Only old binding records
receive new application-requested UUIDv4 values. Final checks compare schemas and
retained records exactly, verify foreign keys/integrity and unchanged journal mode
before commit. Any failure rolls back; a failed/partial backup is retained for
inspection, and no success receipt is emitted. Current-schema execution performs
no DDL or record writes. No protected-store API is invoked.

This consolidates and replaces the earlier Project-only replacement command. There
are no automatic migrations during imports, startup, repository construction, reads
or CRUD. Partial/missing schemas remain explicit errors, never empty fallbacks.

## Verification

`tests/test_database_upgrade.py` runs the actual module/flags in a separate process
against temporary files and covers all three states, backup contents, source-record
validation, exact integer values, account and binding preservation, rollback,
unknown/dependent schema rejection, unchanged journal settings and safe repetition
with registered Projects. Binding/storage/service regressions exercise permanent UUIDs
through reconnect and refresh. Existing frontend tests retain navigation, account
registration and display behavior under `uid` payloads. Synthetic fixtures never
establish live provider access or authorize the live upgrade.
