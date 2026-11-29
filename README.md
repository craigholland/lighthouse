# Lighthouse

Lighthouse is a new, in-development platform for bidirectional communication
and coordination between independently registered AI development agents.

The initial implementation contains only immutable `Project`, `ProjectRole`,
and global `Agent` data types, plus message permission definitions. Application
services, messaging behavior, persistence, registries, and APIs remain undefined.
Further architecture and implementation requirements need explicit approval.

## Repository organization

The [Craig Architecture standards](docs/architecture/standards/README.md) govern
new work. Read [AGENTS.md](AGENTS.md) and the nearest applicable `__ai__.md`.
The repository contains the initial domain foundation and provisional directory
boundaries; these paths grant no further functionality or technology approval.

| Path | Intended responsibility |
| --- | --- |
| [src/frontend/](src/frontend/) | User interface and presentation; [local contract](src/frontend/__ai__.md). |
| [src/backend/](src/backend/) | Initial domain data and permission definitions; reserved services/infrastructure; [local contract](src/backend/__ai__.md). |
| [docs/architecture/standards/](docs/architecture/standards/) | Authoritative Craig Architecture guidance. |
| [docs/development/](docs/development/) | Development guidance and approved decisions; [local contract](docs/development/__ai__.md). |
| [config/](config/) | Future application configuration; format not yet defined. |
| [tests/](tests/) | Focused standard-library tests for the domain foundation. |

The backend's `domain/` contains the initial data types and permission enums.
`services/api/` and infrastructure locations for database, Codex, GitHub, and
SQLite remain reserved. Their contracts, the database/SQLite division, and
the exact API interface await separately approved requirements.

## Historical archive

The [_archive/](_archive/) directory preserves the legacy implementation and
its original relative file structure. Archived code and documentation are
historical references, **not the authoritative architecture, requirements, or
instructions for the new implementation**.
