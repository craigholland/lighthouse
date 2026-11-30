# Lighthouse

Lighthouse is a new, in-development platform for bidirectional communication
and coordination between independently registered AI development agents.

The implementation contains immutable `Project`, `ProjectRole`, and global
`Agent` data types, message permission definitions, and `ProjectService` CRUD
with validated Project models and an injected repository Protocol. `ProjectDB`
implements that Protocol using the shared `SQLiteAdapter` for real in-memory
or file-backed persistence. Messaging, registries, and APIs remain undefined.
Further implementation requires explicit approval.

## Development baseline

Python **3.15 or newer** is the Owner-approved minimum for all implementation
work, declared in [pyproject.toml](pyproject.toml). Pydantic **2.14.4** is the
only direct third-party runtime dependency; its release line supports Python
3.15. Domain objects remain independent of Pydantic. See the
[development verification contract](docs/development/__ai__.md#verification-contract)
for isolated environment setup, commands, and evidence limits.

Future models should distinguish an omitted value using Python's native
sentinel capability, an explicitly supplied `None`, and a concrete value.
Current Project inputs require every field, reject nulls, and use complete
replacement on update; they introduce no sentinel behavior.

## Repository organization

The [Craig Architecture standards](docs/architecture/standards/README.md) govern
new work. Read [AGENTS.md](AGENTS.md) and the nearest applicable `__ai__.md`.
The repository contains the domain foundation, the bounded Project persistence
slice, and provisional directory boundaries; paths grant no further functionality
or technology approval.

| Path | Intended responsibility |
| --- | --- |
| [src/frontend/](src/frontend/) | User interface and presentation; [local contract](src/frontend/__ai__.md). |
| [src/backend/](src/backend/) | Domain data, permission definitions, and Project CRUD with SQLite storage; [local contract](src/backend/__ai__.md). |
| [docs/architecture/standards/](docs/architecture/standards/) | Authoritative Craig Architecture guidance. |
| [docs/development/](docs/development/) | Development guidance and approved decisions; [local contract](docs/development/__ai__.md). |
| [config/](config/) | Future application configuration; format not yet defined. |
| [tests/](tests/) | Focused `unittest` checks for the domain, mocked Project storage, and real temporary SQLite databases. |

The backend's `domain/` contains the initial data types and permission enums.
`infrastructure/database/` owns Project SQL and domain record mapping;
`infrastructure/adapters/sqlite/` owns shared connection and transaction mechanics.
The API, Codex, and GitHub boundaries remain reserved for separately approved work.

## Project persistence

Storage selection is explicit: `SQLiteAdapter(database)` owns one connection,
`ProjectDB(adapter=sqlite)` implements ProjectRepository, and
`ProjectService(repository=project_db)` uses that implementation without knowing
SQLite. Use `":memory:"` or a file path; no mock fallback exists. No application
startup or production configuration is introduced.

ProjectDB creates its single `projects` table during construction using
`CREATE TABLE IF NOT EXISTS`. Each operation uses a separate adapter transaction
scope. Successful scopes commit; exceptions, including commit failures, roll
back and propagate. Nested scopes are rejected. The caller must explicitly call
`sqlite.close()` when finished, including if repository construction fails;
closing releases the connection and rolls back uncommitted work.

## Historical archive

The [_archive/](_archive/) directory preserves the legacy implementation and
its original relative file structure. Archived code and documentation are
historical references, **not the authoritative architecture, requirements, or
instructions for the new implementation**.
