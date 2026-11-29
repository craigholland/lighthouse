# Lighthouse

Lighthouse is a new, in-development platform for bidirectional communication
and coordination between independently registered AI development agents.

The implementation contains immutable `Project`, `ProjectRole`, and global
`Agent` data types, message permission definitions, and `ProjectService` CRUD
with validated Project models and an injected repository Protocol. Only tests
provide storage. Messaging, concrete persistence, registries, and APIs remain
undefined. Further implementation requires explicit approval.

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
The repository contains the domain foundation, the bounded Project service,
and provisional directory boundaries; paths grant no further functionality
or technology approval.

| Path | Intended responsibility |
| --- | --- |
| [src/frontend/](src/frontend/) | User interface and presentation; [local contract](src/frontend/__ai__.md). |
| [src/backend/](src/backend/) | Domain data, permission definitions, and Project CRUD; reserved infrastructure; [local contract](src/backend/__ai__.md). |
| [docs/architecture/standards/](docs/architecture/standards/) | Authoritative Craig Architecture guidance. |
| [docs/development/](docs/development/) | Development guidance and approved decisions; [local contract](docs/development/__ai__.md). |
| [config/](config/) | Future application configuration; format not yet defined. |
| [tests/](tests/) | Focused `unittest` checks for the domain and Project service with test-owned storage. |

The backend's `domain/` contains the initial data types and permission enums.
`services/api/` and infrastructure locations for database, Codex, GitHub, and
SQLite remain reserved. Their contracts, the database/SQLite division, and
the exact API interface await separately approved requirements.

## Historical archive

The [_archive/](_archive/) directory preserves the legacy implementation and
its original relative file structure. Archived code and documentation are
historical references, **not the authoritative architecture, requirements, or
instructions for the new implementation**.
